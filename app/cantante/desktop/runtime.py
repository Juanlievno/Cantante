"""One owner for capture, SHOW and conversation; no Qt widgets in this module."""
import math
import os
from pathlib import Path
import struct
import time
import wave

from cantante.audio.audio_types import ChannelMode
from cantante.audio.envelope import wav_envelope
from cantante.conversation.show_instructions import with_show_instructions
from cantante.conversation.credentials import load_key
from cantante.conversation.gemini_live import GeminiLiveClient, DEFAULT_MODEL, DEFAULT_VOICE
from cantante.face.animator import FaceAnimator, RuntimeState
from cantante.persona.prompt import sanitize_spoken_text
from cantante import telemetry

DEFAULT_PROMPT = (
    'Eres Synthia, una integrante virtual de un espectáculo musical. Conversas con personas del público. '
    'Habla en español como una persona adulta: cercana, tranquila y directa. Responde primero a lo que '
    'te dijeron, normalmente en una o dos frases. No supongas nombres ni inventes acciones físicas. '
    'Evita halagos automáticos, entusiasmo exagerado y chistes forzados. Bromea solo cuando encaje. '
    'Si no entiendes, pregunta brevemente; si no sabes, dilo. Devuelve solo las palabras que deben oírse, '
    'sin emojis, acotaciones, listas ni etiquetas. No menciones detalles internos del sistema.'
)


def load_private_environment(root):
    path = root / 'groq.env'
    if not path.exists():
        return
    for line in path.read_text(encoding='utf-8-sig').splitlines():
        line = line.strip()
        if line.startswith('export '):
            line = line[7:]
        if '=' in line and not line.startswith('#'):
            key, value = line.split('=', 1)
            if key.strip() == 'GROQ_API_KEY':
                os.environ.setdefault('GROQ_API_KEY', value.strip().strip('\"\''))


class Runtime:
    def __init__(self, project, backend=None):
        self.project = project
        self.backend = backend
        self.animator = FaceAnimator()
        self.conversation = None
        self.stt = None
        self.mode = 'face'
        self.level_input = None
        self.monitoring_mic = False
        self.test_playback = None
        self.visual_level = 0.0
        load_private_environment(project.root)

    def audio_backend(self):
        if self.backend is None:
            from cantante.audio.windows_backend import WindowsAudioBackend
            self.backend = WindowsAudioBackend()
        return self.backend

    def devices(self):
        backend = self.audio_backend()
        devices = backend.list_devices()
        apis = backend.sd.query_hostapis()
        raw = backend.sd.query_devices()
        result = []
        for d in devices:
            host = apis[raw[int(d.id)]['hostapi']]['name']
            result.append((d, f'{d.name} [{host}]'))
        return result

    def device_id(self, key):
        settings = self.project.settings
        saved = settings.get(key, 'default')
        if saved == '__none__':
            raise ValueError('Selecciona una entrada/salida disponible para esta función.')
        if saved == 'default':
            return saved
        name = settings.get(key + '_label')
        if name:
            matches = [device for device, label in self.devices() if label == name]
            if len(matches) == 1:
                return matches[0].id
            if len(matches) > 1:
                raise ValueError('Hay dispositivos con el mismo nombre; selecciona una conexión inequívoca.')
            raise ValueError(f'Dispositivo desconectado: {name}. Selecciona otra ruta en Audio / MIDI.')
        raise ValueError('La selección antigua de audio necesita confirmarse en Audio / MIDI.')

    def stop_level(self):
        if self.level_input is not None:
            stream, self.level_input = self.level_input, None
            stream.stop()
        self.monitoring_mic = False

    def start_level(self, *, microphone=False):
        if microphone and self.conversation and getattr(self.conversation, 'ready', False):
            raise ValueError('Desconecta la voz antes de probar otra captura del micrófono.')
        self.stop_level()
        settings = self.project.settings
        prefix = 'conversation' if microphone else 'show'
        stream = self.audio_backend().level_input(self.device_id(prefix + '_input_device'), settings.get(prefix + '_channel_mode', 'mix'))
        stream.start()
        self.level_input = stream
        self.monitoring_mic = microphone

    def set_mode(self, mode):
        previous = self.mode
        self.stop_level()
        if self.conversation:
            if getattr(self.conversation, 'is_streaming', False):
                if mode == 'face':
                    self.reset_conversation()
                else:
                    self.conversation.set_audio_active(mode == 'conversation')
            else:
                self.conversation.interrupt()
        self.mode = mode
        telemetry.event('mode_changed', mode_from=previous, mode_to=mode)
        if mode == 'show' and self.show_audio_available() and self.project.settings.get('show_input_device') != '__none__':
            try:
                self.start_level()
            except Exception as error:
                telemetry.error_event('show_audio_open_failed', error, mode=previous)
                self.mode = 'face'
                raise

    def show_audio_available(self):
        # Wait for the client to confirm device closure, not a fixed delay.
        return self.conversation is None or not getattr(self.conversation, 'audio_active', False)

    def ensure_conversation(self):
        if self.conversation is None:
            settings = self.project.settings
            if settings.get('conversation_provider', 'gemini') == 'gemini':
                from cantante.conversation.streaming_controller import StreamingConversation
                def device(key):
                    value = self.device_id(key)
                    return None if value == 'default' else int(value)
                prompt = settings.get('system_prompt', DEFAULT_PROMPT)
                recipient = settings.get('audience_instructions', {}).get(settings.get('audience', 'direct'), '')
                if recipient.strip():
                    prompt += '\n\n' + recipient
                live_settings = dict(model=settings.get('gemini_model', DEFAULT_MODEL),
                    voice=settings.get('gemini_voice', DEFAULT_VOICE),
                    prompt=prompt,
                    input_device=device('conversation_input_device'), output_device=device('voice_output_device'),
                    channel_selection=settings.get('conversation_channel_mode','mix'))
                self.conversation = StreamingConversation(self.project.root, live_settings, self.animator)
                return self.conversation
            raise ValueError('Este laboratorio usa la voz Gemini del laboratorio original.')
        return self.conversation

    def connect_conversation(self):
        if self.mode == 'show':
            telemetry.event('voice_connect_rejected', reason='show_mode')
            raise ValueError('Selecciona Conversación antes de conectar la voz.')
        if not load_key(self.project.root):
            telemetry.event('voice_connect_rejected', reason='missing_key')
            raise ValueError('Falta la clave Gemini. Guárdala en Configuración → Conversación.')
        self.stop_level()
        telemetry.event('voice_connect_requested')
        self.ensure_conversation().connect()

    def gemini_client(self):
        settings = self.project.settings
        return GeminiLiveClient(api_key=load_key(self.project.root),
            system_prompt=self.conversation_prompt,
            model=settings.get('gemini_model', DEFAULT_MODEL),
            voice=settings.get('gemini_voice', DEFAULT_VOICE),
            diagnostics_path=self.project.root / 'runtime/conversation-diagnostics.jsonl')

    def conversation_prompt(self):
        return with_show_instructions(self.project.settings.get('system_prompt', DEFAULT_PROMPT))

    def press(self):
        if self.mode == 'show':
            raise ValueError('Selecciona Conversación y conecta la voz antes de hablar.')
        self.stop_level()
        self.ensure_conversation().press()

    def release(self):
        if self.conversation:
            self.conversation.release()

    def send(self, text):
        if self.mode == 'show':
            raise ValueError('Selecciona Conversación y conecta la voz antes de enviar texto.')
        self.stop_level()
        self.ensure_conversation().submit_text(text)

    def reset_conversation(self):
        if self.conversation:
            self.conversation.close()
            self.conversation = None

    def tick(self):
        now = int(time.monotonic() * 1000)
        snapshot = self.conversation.tick(now) if self.conversation else None
        busy = self.mode == 'conversation' and snapshot is not None and (snapshot.state != RuntimeState.IDLE or getattr(self.conversation, 'has_failed_turn', False))
        if self.mode == 'show' and self.show_audio_available() and self.level_input is None and self.project.settings.get('show_input_device') != '__none__':
            try:
                self.start_level()
            except Exception:
                self.mode = 'face'
                raise
        level = self.level_input.level() if self.level_input else (getattr(self.conversation, 'mic_level', 0.0) if self.mode == 'conversation' else 0.0)
        if self.level_input and self.level_input.error:
            raise ValueError(self.level_input.error)
        if busy:
            self.visual_level = getattr(snapshot, 'audio_level', 0.0)
            if self.level_input is not None:
                self.stop_level()
            return snapshot.face, snapshot.status, snapshot.error, level, True
        if self.mode == 'show':
            value = level * self.project.settings.get('show_sensitivity', 1.0)
            self.visual_level = value
            low = self.project.settings.get('show_silence_threshold', 0.08)
            high = self.project.settings.get('show_level_thresholds', [0.35, 0.61])[-1]
            mouth = 'closed' if value < low else 'base' if value < high else 'open'
            face = self.animator.update_show(now, mouth)
        else:
            self.visual_level = 0.0
            face = self.animator.update(now, RuntimeState.IDLE)
        return face, 'SHOW' if self.mode == 'show' else snapshot.status if snapshot else ('Biblioteca · inactivo' if self.mode == 'face' else 'Voz desconectada · pulsa Conectar voz'), snapshot.error if snapshot else None, level, False

    def test_output(self):
        if self.conversation and getattr(self.conversation, 'ready', False):
            raise ValueError('Desconecta la voz antes de probar otra salida de audio.')
        if self.conversation and self.conversation.state != RuntimeState.IDLE:
            raise ValueError('Interrumpe la conversación antes de probar la salida')
        path = self.project.root / 'runtime/output-test.wav'
        path.parent.mkdir(parents=True, exist_ok=True)
        rate = 22050
        with wave.open(str(path), 'wb') as audio:
            audio.setnchannels(1); audio.setsampwidth(2); audio.setframerate(rate)
            audio.writeframes(b''.join(struct.pack('<h', int(1800 * math.sin(2 * math.pi * 440 * n / rate))) for n in range(rate // 3)))
        self.test_playback = self.audio_backend().playback(self.device_id('voice_output_device'))
        self.test_playback.start(path)

    def close(self):
        self.stop_level()
        self.reset_conversation()
        if self.test_playback:
            self.test_playback.stop()
