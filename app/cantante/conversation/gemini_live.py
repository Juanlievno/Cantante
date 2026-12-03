"""Bounded PTT/text turns through Google's native-audio Live WebSocket API.

No SDK installation, model fallback, billing operation or background call.
One fresh-session retry is allowed for the specific 1007 audio rejection.
Capture and playback remain owned by Cantante's existing audio backend.
"""
import base64
from dataclasses import dataclass
import json
import logging
from pathlib import Path
import re
import time
import wave
import uuid
from datetime import datetime, timezone

from websockets.sync.client import connect
from websockets.exceptions import ConnectionClosed
from cantante.conversation.show_instructions import is_wait_reply

DEFAULT_MODEL = 'gemini-2.5-flash-native-audio-preview-12-2025'
DEFAULT_VOICE = 'Aoede'
ENDPOINT = 'wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent'
MAX_INPUT_SECONDS = 30
MAX_OUTPUT_BYTES = 24000 * 2 * 60


@dataclass(frozen=True)
class VoiceReply:
    user_text: str
    text: str


def safe_error(error, api_key=''):
    detail = str(error)
    if api_key:
        detail = detail.replace(api_key, '[CLAVE OCULTA]')
    detail = re.sub(r'AIza[A-Za-z0-9_-]+', '[CLAVE OCULTA]', detail)
    detail = re.sub(r'(?i)([?&]key=)[^&\s]+', r'\1[CLAVE OCULTA]', detail)
    if 'No se cambió de proveedor. Detalle:' in detail:
        return detail
    lower = detail.lower()
    if any(term in lower for term in ('429', 'resource_exhausted', 'quota', 'rate limit')):
        hint = 'Cuota de Gemini agotada o límite temporal. Espera y revisa los límites en AI Studio.'
    elif any(term in lower for term in ('401', '403', 'api_key', 'permission_denied', 'unauthenticated')):
        hint = 'Google rechazó la clave o sus permisos. Revisa la clave y el proyecto en AI Studio.'
    elif 'content_type_audio' in lower:
        hint = ('Gemini rechazó el audio de la sesión (1007). Este mensaje no confirma un problema '
                'con la clave ni con la duración de la grabación. Vuelve a intentarlo.')
    elif any(term in lower for term in ('404', 'not_found', 'not found', 'not supported')):
        hint = 'Modelo Gemini no disponible para esta clave o Live API. Revisa el modelo configurado.'
    else:
        hint = 'No se pudo completar la conexión con Gemini Live.'
    return f'{hint} No se cambió de proveedor. Detalle: {detail[:1200]}'


class GeminiLiveClient:
    def __init__(self, *, api_key, system_prompt, model=DEFAULT_MODEL, voice=DEFAULT_VOICE,
                 connector=connect, timeout=45.0, diagnostics_path=None):
        self._key = api_key.strip()
        self.system_prompt = system_prompt
        self.model = model.removeprefix('models/').strip()
        self.voice = voice.strip()
        self._connect = connector
        self.timeout = timeout
        self.diagnostics_path = diagnostics_path
        self.last_diagnostic = {}
        self.progress = None

    def _phase(self, name):
        if self.last_diagnostic.get('phase') == name:
            return
        self.last_diagnostic['phase'] = name
        self.last_diagnostic.setdefault('phases', []).append({'phase': name,
            'seconds': round(time.monotonic() - self._started, 3),
            'attempt': self.last_diagnostic.get('attempts', 1)})
        if self.progress:
            self.progress(name)

    def _diagnostic_end(self):
        self.last_diagnostic['elapsed_s'] = round(time.monotonic() - self._started, 3)
        if self.diagnostics_path:
            try:
                path = Path(self.diagnostics_path)
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open('a', encoding='utf-8') as stream:
                    stream.write(json.dumps(self.last_diagnostic, ensure_ascii=False) + '\n')
            except OSError:
                logging.getLogger(__name__).warning('No se pudo guardar el diagnóstico técnico de Gemini.')

    def validate(self):
        if not self._key:
            raise ValueError('Falta la clave Gemini. Pégala y pulsa Guardar conversación.')
        if len(self._key) > 512 or any(ord(c) < 33 or ord(c) > 126 for c in self._key):
            raise ValueError('La clave Gemini contiene espacios o caracteres no válidos.')
        if not re.fullmatch(r'[a-zA-Z0-9._-]+', self.model):
            raise ValueError('Indica un identificador válido de modelo Gemini Live.')
        if not self.voice:
            raise ValueError('Selecciona una voz Gemini.')

    def _setup(self):
        prompt = self.system_prompt() if callable(self.system_prompt) else self.system_prompt
        return {'setup': {
            'model': 'models/' + self.model,
            'generationConfig': {
                'responseModalities': ['AUDIO'], 'maxOutputTokens': 2048,
                'thinkingConfig': {'thinkingBudget': 0},
                'speechConfig': {'voiceConfig': {'prebuiltVoiceConfig': {'voiceName': self.voice}}},
            },
            'systemInstruction': {'parts': [{'text': prompt}]},
            'inputAudioTranscription': {}, 'outputAudioTranscription': {},
            'realtimeInputConfig': {'automaticActivityDetection': {'disabled': True}},
        }}

    def _socket(self):
        # Keep the key out of URLs, error messages, and user configuration JSON.
        return self._connect(ENDPOINT, additional_headers={'x-goog-api-key': self._key},
                             open_timeout=5, close_timeout=1, max_size=8 * 1024 * 1024)

    @staticmethod
    def _check(deadline, cancelled):
        if cancelled():
            raise ValueError('Conversación Gemini cancelada.')
        if time.monotonic() >= deadline:
            raise ValueError('Gemini agotó el tiempo de espera del turno.')

    def _receive(self, ws, deadline, cancelled, *, poll=False):
        while True:
            self._check(deadline, cancelled)
            try:
                raw = ws.recv(timeout=min(0.2, max(0.001, deadline - time.monotonic())))
            except TimeoutError:
                if poll:
                    return None
                continue
            message = json.loads(raw)
            if not isinstance(message, dict):
                raise ValueError('Respuesta Gemini inválida.')
            if 'error' in message:
                code = message['error'].get('code') if isinstance(message['error'], dict) else None
                if type(code) is int:
                    self.last_diagnostic['api_error_code'] = code
                raise ValueError(json.dumps(message['error'], ensure_ascii=False))
            return message

    def _handshake(self, ws, deadline, cancelled):
        ws.send(json.dumps(self._setup()))
        while 'setupComplete' not in self._receive(ws, deadline, cancelled):
            pass

    def check_connection(self, *, cancelled=lambda: False):
        """Authenticate and validate the model/config only; no microphone or prompt turn."""
        self.validate()
        try:
            deadline = time.monotonic() + min(15, self.timeout)
            self._check(deadline, cancelled)
            with self._socket() as ws:
                self._handshake(ws, deadline, cancelled)
        except Exception as error:
            raise ValueError(safe_error(error, self._key)) from None

    @staticmethod
    def _capture_pcm(path):
        with wave.open(str(path), 'rb') as wav:
            if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate(), wav.getcomptype()) != (1, 2, 16000, 'NONE'):
                raise ValueError('Gemini necesita una captura WAV mono PCM de 16 bits a 16000 Hz.')
            frames = wav.getnframes()
            if frames < 160:
                raise ValueError('No se grabó suficiente audio. Mantén pulsado Hablar mientras hablas.')
            if frames > MAX_INPUT_SECONDS * 16000:
                raise ValueError(f'Habla hasta {MAX_INPUT_SECONDS} segundos por turno para esta prueba.')
            pcm = wav.readframes(frames)
            if len(pcm) != frames * 2:
                raise ValueError('La captura de audio está incompleta.')
            return pcm

    def respond(self, source, history, output, *, cancelled=lambda: False):
        self.validate()
        # Validate audio before opening a session; never submit malformed captures.
        try:
            pcm = None if isinstance(source, str) else self._capture_pcm(source)
        except (OSError, wave.Error) as error:
            raise ValueError('No se pudo leer la captura WAV para Gemini.') from None
        if pcm is None and not source.strip():
            raise ValueError('Escribe una frase para Gemini.')
        turns = [{'role': 'model' if t.role == 'assistant' else 'user',
                  'parts': [{'text': t.content[:4000]}]} for t in tuple(history)[-12:]
                 if t.role in ('user', 'assistant') and t.content]
        if pcm is None:
            turns.append({'role': 'user', 'parts': [{'text': source.strip()}]})
        self._started = time.monotonic()
        self.last_diagnostic = {'request_id': uuid.uuid4().hex[:12], 'outcome': 'pending',
            'started_utc': datetime.now(timezone.utc).isoformat(),
            'input_seconds': None if pcm is None else round(len(pcm) / 32000, 3),
            'audio_bytes': 0, 'input_text_chars': 0, 'generation_complete': False,
            'turn_complete': False, 'usage': {}, 'usage_by_attempt': []}
        try:
            deadline = time.monotonic() + self.timeout
            for attempt in range(2):
                self.last_diagnostic['attempts'] = attempt + 1
                self.last_diagnostic['usage'] = {}
                self.last_diagnostic['usage_by_attempt'].append(self.last_diagnostic['usage'])
                self._check(deadline, cancelled)
                try:
                    reply = self._respond_once(source, pcm, turns, output, deadline, cancelled)
                    self.last_diagnostic['outcome'] = 'success'
                    return reply
                except ConnectionClosed as error:
                    received = error.rcvd
                    if (attempt or received is None or received.code != 1007
                            or 'CONTENT_TYPE_AUDIO' not in received.reason):
                        raise
                    self._check(deadline, cancelled)
                    logging.getLogger(__name__).warning(
                        'Gemini cerró la sesión de audio (1007); un único reintento con el mismo modelo.')
        except Exception as error:
            self.last_diagnostic['outcome'] = 'cancelled' if cancelled() else 'error'
            self.last_diagnostic['error_type'] = type(error).__name__
            phase = self.last_diagnostic.get('phase', 'Conectando')
            detail = safe_error(error, self._key)
            received = self.last_diagnostic['audio_bytes'] > 0
            request_id = self.last_diagnostic['request_id']
            raise ValueError(f'{detail} Etapa: {phase}. Audio recibido: {"sí" if received else "no"}. Solicitud: {request_id}.') from None
        finally:
            self._diagnostic_end()

    def _respond_once(self, source, pcm, turns, output, deadline, cancelled):
        audio = bytearray()
        heard, spoken = [], []
        generated = turn_complete = False
        input_finished = None
        completed_at = last_input_at = None
        self.last_diagnostic.update(audio_bytes=0, input_text_chars=0,
                                    generation_complete=False, turn_complete=False)
        # A retry cannot accidentally reuse audio from the rejected attempt.
        Path(output).unlink(missing_ok=True)
        try:
            self._phase('Conectando')
            with self._socket() as ws:
                self._handshake(ws, deadline, cancelled)
                self._phase('Enviando')
                if pcm is None:
                    ws.send(json.dumps({'clientContent': {'turns': turns, 'turnComplete': True}}))
                else:
                    if turns:
                        ws.send(json.dumps({'clientContent': {'turns': turns, 'turnComplete': False}}))
                    ws.send('{"realtimeInput":{"activityStart":{}}}')
                    for offset in range(0, len(pcm), 32000):
                        self._check(deadline, cancelled)
                        ws.send(json.dumps({'realtimeInput': {'audio': {
                            'mimeType': 'audio/pcm;rate=16000',
                            'data': base64.b64encode(pcm[offset:offset + 32000]).decode('ascii'),
                        }}}))
                    ws.send('{"realtimeInput":{"activityEnd":{}}}')
                self._phase('Esperando respuesta')
                while True:
                    self._check(deadline, cancelled)
                    now = time.monotonic()
                    done = generated or turn_complete
                    has_text = bool(''.join(heard).strip())
                    if done and (pcm is None or (input_finished is True and has_text)):
                        break
                    if turn_complete:
                        # Some model versions omit finished. Drain messages after
                        # turnComplete instead of treating the first fragment as final.
                        quiet_since = max(completed_at, last_input_at or completed_at)
                        if has_text and input_finished is not False and now - quiet_since >= .35:
                            break
                        if now - completed_at >= 2.0:
                            raise ValueError('La transcripción de entrada quedó incompleta; conserva este turno y reinténtalo.')
                    try:
                        message = self._receive(ws, deadline, cancelled, poll=True)
                    except ConnectionClosed as error:
                        # A normal server close after the completed turn is also
                        # a definitive end of the message stream.
                        if (error.rcvd and error.rcvd.code == 1000 and turn_complete
                                and has_text and input_finished is not False):
                            break
                        raise
                    if message is None:
                        continue
                    usage = message.get('usageMetadata', {})
                    for key in ('totalTokenCount', 'promptTokenCount', 'responseTokenCount',
                                'thoughtsTokenCount', 'cachedContentTokenCount'):
                        value = usage.get(key)
                        if type(value) is int and value >= 0:
                            self.last_diagnostic['usage'][key] = value
                    content = message.get('serverContent', {})
                    if content.get('interrupted'):
                        raise ValueError('Gemini interrumpió la respuesta. Inténtalo otra vez.')
                    transcription = content.get('inputTranscription', {})
                    if transcription.get('text'):
                        heard.append(transcription['text'])
                        last_input_at = time.monotonic()
                    if transcription.get('finished') is not None:
                        input_finished = transcription['finished']
                    spoken.append(content.get('outputTranscription', {}).get('text', ''))
                    for part in content.get('modelTurn', {}).get('parts', []):
                        inline = part.get('inlineData')
                        if not inline:
                            continue
                        mime = inline.get('mimeType', '')
                        rate = re.search(r'rate=(\d+)', mime)
                        if not mime.startswith('audio/pcm') or (rate and rate.group(1) != '24000'):
                            raise ValueError('Gemini devolvió un formato de audio no compatible.')
                        audio.extend(base64.b64decode(inline['data'], validate=True))
                        if len(audio) > MAX_OUTPUT_BYTES:
                            raise ValueError('Respuesta de voz demasiado larga; pide una respuesta breve.')
                    generated = generated or content.get('generationComplete', False)
                    if content.get('turnComplete') and not turn_complete:
                        turn_complete = True
                        completed_at = time.monotonic()
                    self.last_diagnostic.update(audio_bytes=len(audio), input_text_chars=sum(map(len, heard)),
                        generation_complete=generated, turn_complete=turn_complete)
                    if (generated or turn_complete) and pcm is not None:
                        self._phase('Completando transcripción')
                    elif audio:
                        self._phase('Recibiendo audio')
                reply = VoiceReply(source.strip() if pcm is None else ''.join(heard).strip(), ''.join(spoken).strip())
                if is_wait_reply(reply.text):
                    return reply
                if not audio or len(audio) % 2:
                    raise ValueError('Gemini terminó sin audio válido. Repite o revisa el diagnóstico.')
                return reply
        finally:
            # Never discard usable received PCM merely because transcription or
            # the network failed later. It is not played until the turn succeeds.
            if audio and len(audio) % 2 == 0 and len(audio) <= MAX_OUTPUT_BYTES:
                with wave.open(str(output), 'wb') as wav:
                    wav.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
                    wav.writeframes(audio)
