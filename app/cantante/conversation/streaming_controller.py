"""Qt-safe adapter between the native streaming client and the full application."""
from pathlib import Path
from queue import Queue, Empty
from threading import Thread, Event

from PySide6.QtCore import QObject, Slot

from cantante.conversation.controller import ConversationSnapshot
from cantante.face.animator import RuntimeState
from cantante import telemetry


class StreamingConversation(QObject):
    is_streaming = True
    has_failed_turn = False

    def __init__(self, root, settings, animator, *, host=None, client_factory=None):
        super().__init__()
        self.root = Path(root)
        self.settings = dict(settings)
        self.animator = animator
        self.host = host
        self.client_factory = client_factory
        self.client = None
        self.ready = False
        self.input_ready = False
        self.audio_active = False
        self._audio_requested = True
        self.state = RuntimeState.IDLE
        self.status = 'Desconectada · pulsa Conectar voz'
        self.error = None
        self.last_user = self.last_answer = ''
        self.mic_level = self.audio_level = 0.0
        self.latency = None
        self.pending = 0
        self.recording = False
        self._busy = False
        self._role = None
        self._results = Queue()
        self._closed = Event()
        self._starter = None

    def connect(self):
        if self._closed.is_set():
            raise ValueError('La conexión se cerró. Vuelve a conectar.')
        if self.client is not None or self._starter is not None:
            return
        if self.host is None:
            from cantante.streaming.host import BackendHost
            self.host = BackendHost(self.root)
        self.status = 'Preparando conexión de voz…'
        self._busy = True
        self.state = RuntimeState.THINKING
        def start():
            try:
                url = self.host.start()
                if self._closed.is_set():
                    self.host.close()
                else:
                    self._results.put(('host', url))
            except Exception as exc:
                if not self._closed.is_set():
                    self._results.put(('error', str(exc)))
        self._starter = Thread(target=start, name='cantante-voice-start', daemon=True)
        self._starter.start()
        telemetry.event('voice_connect_attempt')

    def _poll(self):
        while True:
            try:
                kind, value = self._results.get_nowait()
            except Empty:
                break
            if self._closed.is_set():
                continue
            if kind == 'error':
                telemetry.error_event('voice_host_start_failed', value)
                self._on_event({'type':'error','message':value})
                self._busy = False
                continue
            try:
                if self.client_factory is None:
                    from cantante.streaming.client import VoiceClient
                    self.client_factory = VoiceClient
                self.client = self.client_factory(dict(self.settings, audio_active=self._audio_requested), value)
                self.client.event.connect(self._on_event)
                self.client.start()
            except Exception as exc:
                telemetry.error_event('voice_client_start_failed', exc)
                self._on_event({'type':'error','message':str(exc)})
                self._busy = False

    @Slot(object)
    def _on_event(self, value):
        if self._closed.is_set():
            return
        kind = value.get('type')
        if kind == 'ready':
            self.ready = True
            self.input_ready = value.get('input_ready', True)
            self.audio_active = value.get('audio_active', self._audio_requested)
            self._busy = False
            self.error = None
            self.status = 'Lista · mantén Espacio o Hablar'
            telemetry.event('voice_ready', input_ready=bool(self.input_ready))
        elif kind == 'audio_route':
            self.audio_active = bool(value.get('active'))
            self.input_ready = bool(value.get('input_ready')) and self._audio_requested
            self.mic_level = self.audio_level = 0.0
            if not self.audio_active:
                self.recording = self._busy = False
                self.pending = 0
            self.status = ('Lista · mantén Espacio o Hablar' if self.input_ready else
                           'Voz conectada · audio reservado para SHOW' if not self._audio_requested else
                           'Revisa la ruta de audio de conversación')
        elif kind == 'status':
            self.status = value.get('text', '')
        elif kind == 'error':
            self.error = self.error or value.get('message', 'Error de voz')
            self.status = self.error
            telemetry.error_event('voice_error', self.error)
        elif kind == 'disconnected':
            self.ready = False
            self.input_ready = False
            self.audio_active = False
            self._busy = self.recording = False
            self.pending = 0
            self.audio_level = self.mic_level = 0.0
            self.status = self.error or 'Desconectada · vuelve a conectar'
            telemetry.event('voice_disconnected', reason=self.error)
        elif kind == 'level':
            self.audio_level = float(value.get('value', 0))
        elif kind == 'mic_level':
            self.mic_level = float(value.get('value', 0))
        elif kind == 'latency':
            self.latency = float(value['seconds'])
            telemetry.observe_latency('voice_turn', self.latency * 1000.0)
        elif kind == 'queue':
            self.pending = int(value.get('pending', 0))
        elif kind == 'activity':
            self._busy = bool(value.get('busy'))
            self.pending = int(value.get('pending', self.pending))
        elif kind == 'turn_start':
            self._busy = True
            self.last_answer = ''
            self._role = None
        elif kind == 'transcript':
            role = value.get('role')
            field = 'last_user' if role == 'user' else 'last_answer'
            previous = getattr(self, field) if self._role == role else ''
            setattr(self, field, previous + value.get('text', ''))
            self._role = role
        self._update_state()

    def _update_state(self):
        # Current playback keeps animating even while the next turn is recorded.
        self.state = (RuntimeState.SPEAKING if self.audio_level > .001 else
                      RuntimeState.LISTENING if self.recording else
                      RuntimeState.THINKING if self._busy or self.pending else RuntimeState.IDLE)

    def press(self):
        if not self.ready:
            raise ValueError('Conecta la voz y espera a que esté lista antes de hablar.')
        if not self.input_ready:
            raise ValueError('El micrófono no está disponible. Revisa Audio / MIDI; puedes conversar por texto.')
        if self.recording:
            return
        self.recording = True
        self._busy = True
        self.client.command({'type':'ptt_start'})
        self._update_state()

    def set_audio_active(self, active):
        if active == self._audio_requested:
            return
        self._audio_requested = active
        self.input_ready = False
        if not active:
            self.recording = self._busy = False
            self.pending = 0
            self.audio_level = self.mic_level = 0.0
        if self.client:
            self.client.command({'type':'audio_active', 'enabled':active})
        self._update_state()

    def release(self):
        if not self.recording:
            return
        self.recording = False
        if self.client:
            self.client.command({'type':'ptt_end'})
        self._update_state()

    def submit_text(self, text):
        if not self.ready:
            raise ValueError('Conecta la voz y espera a que esté lista antes de enviar.')
        self._busy = True
        self.client.command({'type':'text', 'text':text})
        self._update_state()

    def interrupt(self):
        self.release()
        if self.client:
            self.client.command({'type':'interrupt'})
        self.recording = self._busy = False
        self.audio_level = 0.0
        self.pending = 0
        self._update_state()

    def tick(self, now_ms):
        self._poll()
        self._update_state()
        return ConversationSnapshot(self.state, self.animator.update(now_ms, self.state, self.audio_level),
                                    self.status, self.error, self.audio_level)

    def close(self):
        self._closed.set()
        telemetry.event('voice_closed')
        self.ready = False
        self.input_ready = False
        self.audio_active = False
        if self.client:
            self.client.shutdown()
            if not self.client.wait(3000):
                raise RuntimeError('El audio aún se está cerrando; espera antes de cambiar de modo.')
            self.client = None
        if self.host:
            self.host.close()
        self.recording = self._busy = False
        self.audio_level = self.mic_level = 0.0
        self.pending = 0
        self.state = RuntimeState.IDLE
