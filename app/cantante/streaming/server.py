"""Local Elato/Pipecat Gemini voice bridge. No database, other provider or browser required.

Pipeline and PCM protocol adapted from ElatoAI FastAPI (MIT); see THIRD_PARTY.md.
Pipecat 1.11.0 is pinned because readiness/error checks use its internal session state.
"""
import asyncio
import json
import os
from pathlib import Path
import re
import time
from urllib.parse import urlparse

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from loguru import logger
from pipecat.frames.frames import (
    Frame, InputAudioRawFrame, OutputAudioRawFrame, InputTextRawFrame,
    TranscriptionFrame, LLMTextFrame, LLMFullResponseEndFrame,
    InterruptionFrame, ErrorFrame, LLMContextFrame,
    LLMFullResponseStartFrame, LLMMessagesAppendFrame,
)
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineWorker, PipelineParams
from pipecat.workers.runner import WorkerRunner
from pipecat.processors.frame_processor import FrameProcessor, FrameDirection
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.services.google.gemini_live.llm import GeminiVADParams
from .live_service import CantanteLiveService as GeminiLiveLLMService, AudioStreamEndFrame

ROOT = Path(__file__).resolve().parents[3]
app = FastAPI(docs_url=None, redoc_url=None)
_busy = False

def safe_error(error, key=''):
    message = str(error)
    if key:
        message = message.replace(key, '[clave oculta]')
    message = re.sub(r'AIza[\w-]+', '[clave oculta]', message)
    message = re.sub(r'(?i)([?&]key=)[^&\s]+', r'\1[oculta]', message)
    return message[:800]

def load_key():
    path = ROOT / 'config/gemini-private.json'
    key = os.environ.get('GEMINI_API_KEY', '')
    if not key and path.exists():
        key = json.loads(path.read_text(encoding='utf-8')).get('api_key', '')
    if not key.strip():
        raise ValueError('Falta la clave local: config/gemini-private.json o GEMINI_API_KEY.')
    return key.strip()

def allowed_origin(origin):
    if not origin:
        return True
    parsed = urlparse(origin)
    return False  # Native client only; browser origins are not served in 0.4.6.

def settings():
    data = json.loads((ROOT / 'config/user-settings.json').read_text(encoding='utf-8'))
    return {'model': data.get('gemini_model', ''), 'voice': data.get('gemini_voice', 'Aoede'), 'prompt': data.get('system_prompt', '')}

@app.get('/healthz')
async def health():
    return {'ok': True, 'app': 'Cantante-Lab-Integrado', 'busy': _busy, 'pid': os.getpid(), 'instance': os.environ.get('CANTANTE_HOST_TOKEN', '')}

@app.get('/config')
async def config():
    return settings()

class ClientOutput(FrameProcessor):
    def __init__(self, websocket, key=''):
        super().__init__()
        self.ws = websocket
        self.key = key
        self.lock = asyncio.Lock()
        self.suppressed = False
        self.side_events = asyncio.Queue(maxsize=200)
        self.waiting_since = None

    async def event(self, value):
        async with self.lock:
            await self.ws.send_json(value)

    async def forward_audio(self, audio):
        self.waiting_since = None
        if not self.suppressed:
            async with self.lock:
                await self.ws.send_bytes(audio)

    async def side_writer(self):
        log_path = ROOT / 'runtime/transcripts.jsonl'
        log_path.parent.mkdir(exist_ok=True)
        while True:
            value = await self.side_events.get()
            await self.event(value)
            record = {'time': time.time(), **value}
            def write():
                with log_path.open('a', encoding='utf-8') as stream:
                    stream.write(json.dumps(record, ensure_ascii=False) + '\n')
            await asyncio.to_thread(write)

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if direction == FrameDirection.DOWNSTREAM:
            if isinstance(frame, OutputAudioRawFrame):
                await self.forward_audio(frame.audio)
            elif isinstance(frame, (TranscriptionFrame, LLMTextFrame)):
                event = dict(type='transcript', role='user' if isinstance(frame, TranscriptionFrame) else 'assistant', text=frame.text)
                if not self.side_events.full():
                    self.side_events.put_nowait(event)
            elif isinstance(frame, InterruptionFrame):
                self.suppressed = False
                await self.event(dict(type='interrupted'))
            elif isinstance(frame, LLMFullResponseStartFrame):
                self.suppressed = False
                await self.event(dict(type='turn_start'))
            elif isinstance(frame, LLMFullResponseEndFrame):
                await self.event(dict(type='turn_end'))
            elif isinstance(frame, ErrorFrame):
                await self.event(dict(type='error', message=safe_error(frame.error, self.key)))
        await self.push_frame(frame, direction)


class InputEvents(FrameProcessor):
    """Gemini sends recognized user speech upstream; keep it off the audio path."""
    def __init__(self, output):
        super().__init__()
        self.output = output

    async def process_frame(self, frame, direction):
        await super().process_frame(frame, direction)
        if direction == FrameDirection.UPSTREAM and isinstance(frame, TranscriptionFrame):
            if not self.output.side_events.full():
                self.output.side_events.put_nowait(dict(type='transcript', role='user', text=frame.text))
        await self.push_frame(frame, direction)


@app.websocket('/ws/cantante')
async def voice(websocket: WebSocket):
    global _busy
    if not allowed_origin(websocket.headers.get('origin')):
        await websocket.close(code=1008)
        return
    await websocket.accept()
    if _busy:
        await websocket.send_json(dict(type='error', message='Ya hay una conversación activa en esta versión. Desconéctala primero.'))
        await websocket.close()
        return
    _busy = True
    task = None
    running = None
    side_writer = None
    monitor = None
    key = ''
    try:
        incoming = await asyncio.wait_for(websocket.receive_json(), timeout=10)
        if incoming.get('type') != 'config':
            raise ValueError('Falta configuración inicial.')
        conf = {**settings(), **{k: incoming[k] for k in ('model', 'voice', 'prompt') if k in incoming}}
        if any(not isinstance(v, str) for v in conf.values()) or len(conf['prompt']) > 18000:
            raise ValueError('Configuración inválida.')
        key = load_key()
        # Suppress verbose provider logs: they may contain transcripts/configuration.
        logger.remove()
        logger.add(lambda msg: print(safe_error(str(msg), key), flush=True), level='DEBUG' if os.environ.get('CANTANTE_DEBUG') == '1' else 'WARNING')
        output = ClientOutput(websocket, key)
        side_writer = asyncio.create_task(output.side_writer())
        service_settings = dict(model=conf['model'].removeprefix('models/'), voice=conf['voice'],
                                system_instruction=conf['prompt'],
                                vad=GeminiVADParams(disabled=False, silence_duration_ms=300),
                                max_tokens=1024)
        if 'gemini-2.5' in conf['model']:
            service_settings['thinking'] = {'thinking_budget': 0}
        llm = GeminiLiveLLMService(api_key=key, inference_on_context_initialization=False,
                                  settings=GeminiLiveLLMService.Settings(**service_settings))
        pipeline = Pipeline([InputEvents(output), llm, output])
        task = PipelineWorker(pipeline,
                           # Stage pauses are intentional. Do not close the local
                           # engine or send keepalive audio just to reset its timer.
                           idle_timeout_secs=None,
                           idle_timeout_frames=(InputAudioRawFrame, OutputAudioRawFrame, LLMMessagesAppendFrame, TranscriptionFrame),
                           params=PipelineParams(audio_in_sample_rate=16000,
                           audio_out_sample_rate=24000, enable_metrics=True))
        @task.event_handler('on_pipeline_error')
        async def pipeline_error(worker, frame):
            logger.warning('Pipeline: {}', safe_error(frame.error, key))
            await output.event(dict(type='error', message=safe_error(frame.error, key)))
            if frame.fatal:
                await websocket.close(code=1011)
        runner = WorkerRunner(handle_sigint=False)
        running = asyncio.create_task(runner.run(task))
        await task.queue_frame(LLMContextFrame(LLMContext()))
        await output.event(dict(type='status', text='Conectando con Gemini…'))
        deadline = time.monotonic() + 25
        while not llm._ready_for_realtime_input:
            if running.done():
                await running
                raise RuntimeError('El motor se cerró antes de conectar.')
            conn = getattr(llm, '_connection_task', None)
            if conn and conn.done():
                error = conn.exception()
                if error:
                    raise error
            if time.monotonic() > deadline:
                raise TimeoutError('Gemini no confirmó la sesión en 25 segundos. Reconecta.')
            await asyncio.sleep(.025)
        await output.event(dict(type='ready', input_rate=16000, output_rate=24000))
        async def watch():
            while True:
                await asyncio.sleep(.5)
                if running.done():
                    await output.event(dict(type='error', message='El motor se detuvo. Desconecta y vuelve a conectar; la conversación puede reiniciarse.'))
                    await websocket.close(code=1011)
                    return
                connection = getattr(llm, '_connection_task', None)
                if connection and connection.done() and not connection.cancelled():
                    error = connection.exception()
                    if error:
                        await output.event(dict(type='error', message=safe_error(error, key)))
                        await websocket.close(code=1011)
                        return
                if output.waiting_since and time.monotonic() - output.waiting_since > 15:
                    output.waiting_since = None
                    await output.event(dict(type='status', text='Gemini no ha devuelto audio en 15 s. Puedes repetir o interrumpir; el log no bloquea la voz.'))
        monitor = asyncio.create_task(watch())
        while True:
            message = await websocket.receive()
            if message['type'] == 'websocket.disconnect':
                break
            if message.get('bytes') is not None:
                data = message['bytes']
                if len(data) % 2 or len(data) > 32000:
                    raise ValueError('Fragmento PCM inválido.')
                await task.queue_frame(InputAudioRawFrame(audio=data, sample_rate=16000, num_channels=1))
            elif message.get('text'):
                data = json.loads(message['text'])
                if data.get('type') == 'text':
                    text = str(data.get('text', '')).strip()[:4000]
                    if text:
                        output.waiting_since = time.monotonic()
                        await output.event(dict(type='transcript', role='user', text=text))
                        await task.queue_frame(LLMMessagesAppendFrame(messages=[{'role': 'user', 'content': text}], run_llm=True))
                elif data.get('type') == 'interrupt':
                    output.suppressed = True
                    output.waiting_since = None
                    # Stop local playback without resetting the provider's turn flags.
                    # Silence packets must not unmute the response being interrupted.
                    await output.event(dict(type='interrupted'))
                elif data.get('type') == 'end_of_speech':
                    output.waiting_since = time.monotonic()
                    await task.queue_frame(AudioStreamEndFrame())
                    logger.debug('PTT: cierre explícito de actividad enviado al motor.')
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        logger.warning('Conexión: {}', safe_error(exc, key))
        try:
            await websocket.send_json(dict(type='error', message=safe_error(exc, key)))
        except Exception:
            pass
    finally:
        if monitor:
            monitor.cancel()
            await asyncio.gather(monitor, return_exceptions=True)
        if task:
            await task.cancel()
        if running:
            try:
                await asyncio.wait_for(running, timeout=5)
            except (Exception, asyncio.CancelledError):
                running.cancel()
        if side_writer:
            side_writer.cancel()
            await asyncio.gather(side_writer, return_exceptions=True)
        try:
            await websocket.close()
        except Exception:
            pass
        _busy = False


if __name__ == '__main__':
    import uvicorn
    uvicorn.run(app, host='127.0.0.1', port=int(os.environ['CANTANTE_PORT']), log_level='warning')
