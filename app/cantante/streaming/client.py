"""Native Qt audio client; local websocket only. Secrets stay in the server."""
import asyncio
import json
import time
import threading
from collections import deque

import numpy as np
import sounddevice as sd
import soxr
from PySide6.QtCore import QThread, Signal
from websockets.asyncio.client import connect
from .audio_stream import PCMQueue
from cantante import telemetry


class VoiceClient(QThread):
    event = Signal(object)

    def __init__(self, settings, url='ws://127.0.0.1:8767/ws/cantante'):
        super().__init__()
        self.settings = dict(settings)
        self.url = url
        self.loop = None
        self.ws = None
        self.outgoing = None
        self.playback = PCMQueue()
        self._talk = False
        self._auto = False
        self._closing = threading.Event()
        self._speaking = False
        self._last_voice = None
        self._measure = False
        self._last_level = 0.0
        self._streams = []
        self._main_task = None
        self._resample_out = None
        self._pending = deque()
        self._response_pending = False
        self._response_done = False
        self._output_until = 0.0
        self._deferred = None
        self._deferred_size = 0
        self._discard_capture = False
        self._send_epoch = 0
        self._capture_serial = 0
        self._captured_bytes = 0
        self._silence_remaining = 0
        self._first_error = None
        self._last_activity = None
        self._mic_error = None
        self._audio_active = self.settings.get('audio_active', True)
        self._server_ready = False
        self._accept_audio = self._audio_active
        self._sending_replay = False

    def _activity(self):
        snapshot = dict(type='activity', busy=bool(self._response_pending or self._pending),
                        recording=bool(self._talk and not self._discard_capture), pending=len(self._pending))
        if snapshot != self._last_activity:
            self._last_activity = snapshot
            self.event.emit(snapshot)

    def _status(self, text):
        self.event.emit(dict(type='status', text=text))
        self.event.emit(dict(type='queue', pending=len(self._pending)))
        self._activity()

    def _input_pcm(self, pcm, capture_serial=None):
        if not self._audio_active:
            return
        # The PortAudio callback and button events run on different threads.
        # A late packet from a released recording must not bypass its queue.
        if capture_serial is not None and (capture_serial != self._capture_serial or not self._talk):
            return
        if self._discard_capture:
            return
        if self._talk:
            self._captured_bytes += len(pcm)
        if self._deferred is not None:
            self._deferred_size += len(pcm)
            if self._deferred_size > 16000 * 2 * 30:
                self._deferred = None
                self._discard_capture = True
                telemetry.event('capture_discarded_too_long', seconds=30)
                self._status('La grabación en cola superó 30 s; se descartó. Graba una frase más breve.')
            else:
                self._deferred.append(pcm)
        else:
            self._put(pcm)

    def _begin_response(self):
        self._response_pending = True
        self._response_done = False

    def _advance_turns(self):
        if not self._audio_active:
            return
        self._activity()
        # Independent of microphone capture: the user may already be recording
        # the queued turn while Gemini still needs silence to finish this one.
        if self._silence_remaining:
            self._put(bytes(640))
            self._silence_remaining -= 1
            if not self._silence_remaining:
                self._put(dict(type='end_of_speech'))
            return
        # A provider end event can arrive while several seconds remain in the DAC.
        if self._talk and self._deferred is None:
            return
        if self._response_pending:
            if not self._response_done or self.playback.pending_bytes or time.monotonic() < self._output_until:
                return
            self._response_pending = False
            if not self._talk and not self._pending:
                self._status('Lista · mantén el botón o Espacio para hablar')
        if self._talk or not self._pending:
            return
        message, released_at = self._pending.popleft()
        self._begin_response()
        self._last_voice = released_at
        self._measure = True
        self._put(message)
        self._status(f'Enviando intervención en cola · pendientes: {len(self._pending)}')

    def command(self, message):
        if self.loop and not self._closing.is_set():
            self.loop.call_soon_threadsafe(self._command, dict(message))

    def shutdown(self):
        self._closing.set()
        if self.loop and not self.loop.is_closed():
            self.loop.call_soon_threadsafe(self._close)

    def _close(self):
        if self._main_task:
            self._main_task.cancel()

    def _background_finished(self, task):
        if task.cancelled() or self._closing.is_set():
            return
        error = task.exception()
        if error:
            telemetry.error_event('voice_socket_send_failed', error)
            self.event.emit(dict(type='error', message=f'Falló el envío de voz: {str(error)[:300]}. Reconecta.'))
            self._closing.set()
            self._close()

    def _put(self, message):
        if self.outgoing is None or self._closing.is_set():
            return
        try:
            self.outgoing.put_nowait(message)
        except asyncio.QueueFull:
            telemetry.event('audio_out_queue_full')
            self.event.emit(dict(type='error', message='La conexión no consume el audio a tiempo. Reconecta.'))
            self._closing.set()
            self._close()

    def _command(self, message):
        kind = message.get('type')
        if kind == 'audio_active':
            active = bool(message.get('enabled'))
            self._audio_active = active
            try:
                if not active:
                    unfinished_input = (self._silence_remaining or self._sending_replay or
                                        (self._talk and self._deferred is None and self._captured_bytes))
                    self._command({'type':'interrupt'})
                    if unfinished_input:
                        self._put({'type':'end_of_speech'})
                    self._talk = self._auto = False
                    self._capture_serial += 1
                    self._accept_audio = False
                    self._output_until = 0.0
                    self._close_audio()
                elif self._server_ready and not self._streams:
                    self._open_audio()
                self.event.emit(dict(type='audio_route', active=active and self._server_ready,
                                     input_ready=active and self._server_ready and self._mic_error is None))
            except Exception as exc:
                telemetry.error_event('audio_route_change_failed', exc)
                self.event.emit(dict(type='error', message=f'No se pudo cambiar la ruta de audio: {exc}'))
                self.event.emit(dict(type='audio_route', active=bool(self._streams), input_ready=False))
            return
        if not self._audio_active and kind in ('ptt_start', 'ptt_end', 'text'):
            return
        if kind == 'ptt_start':
            if self._mic_error:
                self._status(self._mic_error)
                return
            if self._talk:
                return
            self._talk = True
            self._accept_audio = True
            self._capture_serial += 1
            self._captured_bytes = 0
            self._discard_capture = len(self._pending) >= 3
            if self._discard_capture:
                telemetry.event('capture_rejected_queue_full', pending=len(self._pending))
                self._status('Hay 3 intervenciones en cola. Espera a que avance antes de grabar otra.')
                return
            self._deferred = [] if self._response_pending or self._pending or self.playback.pending_bytes else None
            self._deferred_size = 0
            if self._deferred is None:
                self._silence_remaining = 0
                self._begin_response()
            self._status('Grabando para la cola; Synthia seguirá hablando.' if self._deferred is not None else 'Te escucho…')
        elif kind == 'ptt_end':
            if not self._talk:
                return
            self._talk = False
            if self._discard_capture:
                self._discard_capture = False
                return
            if self._deferred is not None:
                if self._deferred:
                    chunks = self._deferred + [bytes(640)] * 33
                    self._pending.append((('replay', chunks, self._send_epoch), time.monotonic()))
                    self._status(f'Intervención guardada en cola · pendientes: {len(self._pending)}')
                self._deferred = None
                return
            if not self._captured_bytes:
                self._response_pending = False
                self._measure = False
                self._status('No se grabó audio. Mantén pulsado mientras hablas.')
                return
            # Server VAD gets a bounded silence tail while the socket stays open.
            self._silence_remaining = 33
            self._last_voice = time.monotonic()
            self._measure = True
            self._status('Esperando la respuesta… Puedes grabar la siguiente intervención en cola.')
        elif kind == 'auto':
            self._status('Usa pulsar para hablar.')
            return
            if message.get('enabled') and (self._pending or self._deferred is not None):
                self.event.emit(dict(type='auto_rejected'))
                self._status('Termina la cola antes de activar la escucha continua.')
                return
            self._auto = bool(message.get('enabled'))
            if not self._auto:
                self._silence_remaining = 33
        elif kind == 'interrupt':
            self._pending.clear()
            self._deferred = None
            self._discard_capture = self._talk
            self._response_pending = False
            self._response_done = False
            self._silence_remaining = 0
            self._send_epoch += 1
            self.playback.clear()
            self.event.emit(dict(type='level', value=0.0))
            self._measure = False
            self._put(message)
            self._status('Respuesta interrumpida · cola vacía')
        elif kind == 'text':
            self._accept_audio = True
            if self._response_pending or self._talk or self._pending or self.playback.pending_bytes:
                # Reserve a slot for an in-progress recording to keep the bound.
                if len(self._pending) + (self._deferred is not None) >= 3:
                    self._status('Cola llena (3 intervenciones). El texto no se envió; vuelve a escribirlo cuando avance.')
                    return
                self._pending.append((message, time.monotonic()))
                self._status(f'Texto guardado en cola · pendientes: {len(self._pending)}')
                return
            self._begin_response()
            self._last_voice = time.monotonic()
            self._measure = True
            self._put(message)

    def _close_audio(self):
        for stream in tuple(self._streams):
            stream.stop()
            stream.close()
            self._streams.remove(stream)

    def _receive_audio(self, message):
        # Do not replay a cancelled response when returning from SHOW.
        if not self._audio_active or not self._accept_audio:
            return
        if not self._response_pending:
            self._begin_response()
        if self._resample_out:
            samples = np.frombuffer(message, '<i2').astype('float32')/32768
            samples = self._resample_out.resample_chunk(samples)
            message = (np.clip(samples, -1, 1)*32767).astype('<i2').tobytes()
        self.playback.push(message)

    def _open_audio(self):
        self._mic_error = None
        output = self.settings.get('output_device')
        info = sd.query_devices(output, 'output')
        rate = 24000
        try:
            sd.check_output_settings(device=output, channels=1, samplerate=rate, dtype='int16')
        except sd.PortAudioError:
            rate = int(info['default_samplerate'])
        self.playback = PCMQueue(sample_rate=rate)
        self._resample_out = soxr.ResampleStream(24000, rate, 1, dtype='float32', quality='LQ') if rate != 24000 else None

        def speaker(outdata, frames, timing, status):
            had_audio = self.playback.pending_bytes > 0
            now = time.monotonic()
            if had_audio:
                self._output_until = now + max(0, timing.outputBufferDacTime - timing.currentTime) + frames / rate
            block, level = self.playback.read(frames)
            outdata[:] = block
            if level > .001 and self._measure and self._last_voice:
                self._measure = False
                # Estimated DAC start includes PortAudio's hardware buffer delay.
                delay = max(0, timing.outputBufferDacTime - timing.currentTime)
                self.event.emit(dict(type='latency', seconds=now + delay - self._last_voice))
            if now - self._last_level > .035:
                self._last_level = now
                self.event.emit(dict(type='level', value=min(1., level * 4)))
        stream = sd.RawOutputStream(device=output, samplerate=rate, channels=1,
                                    dtype='int16', blocksize=int(rate*.02), callback=speaker)
        stream.start()
        telemetry.event('audio_output_opened', sample_rate=rate, device=str(output))
        self._streams.append(stream)

        device = self.settings.get('input_device')
        try:
            info = sd.query_devices(device, 'input')
            source_rate = int(info['default_samplerate'])
            index = int(self.settings.get('input_channel', -1))
            from cantante.audio.channels import selected_channels
            chosen = selected_channels(self.settings.get('channel_selection', 'mix' if index < 0 else f'channels:{index}'), info['max_input_channels'])
            channels = max(chosen)+1
            resampler = soxr.ResampleStream(source_rate, 16000, 1, dtype='float32', quality='LQ')
            last_mic = [0.]
            def microphone(indata, frames, timing, status):
                if self._closing.is_set() or not self._audio_active:
                    return
                mono = indata[:, chosen].mean(axis=1)
                level = float(np.sqrt(np.mean(mono*mono)))
                now = time.monotonic()
                if now-last_mic[0] > .08:
                    last_mic[0] = now
                    self.event.emit(dict(type='mic_level', value=min(1., level*4)))
                active = self._talk or self._auto
                capture_serial = self._capture_serial if self._talk else None
                if self._auto and level > .012:
                    self._last_voice = now
                    self._measure = True
                if not active:
                    return
                samples = resampler.resample_chunk(mono)
                pcm = (np.clip(samples, -1, 1)*32767).astype('<i2').tobytes()
                if pcm:
                    self.loop.call_soon_threadsafe(self._input_pcm, pcm, capture_serial)
            stream = sd.InputStream(device=device, samplerate=source_rate, channels=channels,
                                    dtype='float32', blocksize=int(source_rate*.02), callback=microphone)
            stream.start()
            self._streams.append(stream)
        except Exception as exc:
            telemetry.error_event('audio_input_unavailable', exc, device=str(device))
            self._mic_error = f'Micrófono no disponible ({exc}). Puedes conversar escribiendo; revisa la entrada y reconecta para hablar.'

    def _handle_server_event(self, event):
        kind = event.get('type')
        if kind == 'error':
            self._first_error = self._first_error or event.get('message')
        if kind == 'ready':
            self._server_ready = True
            if not self._closing.is_set():
                if self._audio_active:
                    self._open_audio()
                self.event.emit(dict(event, audio_active=self._audio_active,
                                     input_ready=self._audio_active and self._mic_error is None))
                if self._mic_error:
                    self.event.emit(dict(type='status', text=self._mic_error))
            return
        elif kind in ('turn_start', 'turn_end') and not self._accept_audio:
            return
        elif kind == 'interrupted':
            # Gemini interruptions end a response without LLMFullResponseEndFrame.
            self.playback.clear()
            self._output_until = 0
            self._response_done = True
            self.event.emit(dict(type='level', value=0.))
        elif kind == 'turn_start':
            self._begin_response()
        elif kind == 'turn_end':
            self._response_done = True
        self.event.emit(event)

    async def _session(self):
        self.loop = asyncio.get_running_loop()
        self._main_task = asyncio.current_task()
        self.outgoing = asyncio.Queue(maxsize=100)
        try:
            if self._closing.is_set():
                return
            async with connect(self.url, proxy=None, max_size=2**21, open_timeout=15) as ws:
                self.ws = ws
                if self._closing.is_set():
                    return
                settings = {k: self.settings[k] for k in ('model', 'voice', 'prompt') if k in self.settings}
                await ws.send(json.dumps(dict(type='config', **settings)))
                async def sender():
                    while not self._closing.is_set():
                        value = await self.outgoing.get()
                        if isinstance(value, tuple) and value[0] == 'replay':
                            if value[2] != self._send_epoch:
                                continue
                            self._sending_replay = True
                            for chunk in value[1]:
                                if value[2] != self._send_epoch:
                                    break
                                await ws.send(chunk)
                                await asyncio.sleep(len(chunk) / 32000)
                            if value[2] == self._send_epoch:
                                await ws.send(json.dumps(dict(type='end_of_speech')))
                            self._sending_replay = False
                            continue
                        await ws.send(value if isinstance(value, bytes) else json.dumps(value))
                task = asyncio.create_task(sender())
                async def advance():
                    while True:
                        self._advance_turns()
                        await asyncio.sleep(.02)
                queue_task = asyncio.create_task(advance())
                task.add_done_callback(self._background_finished)
                queue_task.add_done_callback(self._background_finished)
                try:
                    async for message in ws:
                        if isinstance(message, bytes):
                            self._receive_audio(message)
                        else:
                            event = json.loads(message)
                            self._handle_server_event(event)
                finally:
                    task.cancel()
                    queue_task.cancel()
                    await asyncio.gather(task, queue_task, return_exceptions=True)
        finally:
            self.ws = None
            self._closing.set()
            for stream in self._streams:
                stream.stop()
                stream.close()
            self._streams.clear()
            self.playback.clear()
            self._pending.clear()
            self._deferred = None
            self.event.emit(dict(type='level', value=0.))
            self.event.emit(dict(type='disconnected'))

    def run(self):
        try:
            asyncio.run(self._session())
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            self.event.emit(dict(type='error', message=self._first_error or str(exc)[:500]))
        finally:
            self.loop = None
