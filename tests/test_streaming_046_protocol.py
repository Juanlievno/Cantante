"""Real ASGI/Pipecat transport with an in-process provider substitute."""
import asyncio
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch, AsyncMock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))
from cantante.streaming import server
from cantante.streaming.client import VoiceClient
from cantante.streaming.live_service import AudioStreamEndFrame


class ProtocolTests(unittest.TestCase):
    def test_release_configuration_does_not_expose_secrets_or_web(self):
        from fastapi.testclient import TestClient
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'config').mkdir()
            (root / 'config/user-settings.json').write_text(json.dumps(dict(gemini_model='model', gemini_voice='voice', system_prompt='prompt', api_key='secret')))
            with patch.object(server, 'ROOT', root), TestClient(server.app) as client:
                self.assertEqual(client.get('/config').json(), dict(model='model', voice='voice', prompt='prompt'))
                self.assertEqual(client.get('/web/').status_code, 404)
                self.assertEqual(client.get('/healthz').json()['app'], 'Cantante-Lab-Integrado')
        self.assertTrue(server.allowed_origin(None))
        self.assertFalse(server.allowed_origin('http://localhost:8767'))

    def test_manual_audio_frames_are_ordered_and_response_streams_before_text(self):
        from fastapi.testclient import TestClient
        from pipecat.processors.frame_processor import FrameProcessor
        from pipecat.frames.frames import LLMContextFrame, InputAudioRawFrame, OutputAudioRawFrame, LLMFullResponseEndFrame, LLMTextFrame
        seen = []
        class Provider(FrameProcessor):
            Settings = staticmethod(lambda **kwargs: kwargs)
            def __init__(self, **kwargs):
                super().__init__()
                self._ready_for_realtime_input = False
                seen.append(('vad_disabled', kwargs['settings']['vad'].disabled))
            async def process_frame(self, frame, direction):
                await super().process_frame(frame, direction)
                if isinstance(frame, LLMContextFrame):
                    self._ready_for_realtime_input = True
                elif isinstance(frame, InputAudioRawFrame):
                    seen.append(frame.audio)
                elif isinstance(frame, AudioStreamEndFrame):
                    seen.append('end')
                    await self.push_frame(OutputAudioRawFrame(audio=b'\x00\x10'*480, sample_rate=24000, num_channels=1))
                    await self.push_frame(LLMTextFrame('Audio primero.'))
                    await self.push_frame(LLMFullResponseEndFrame())
                else:
                    await self.push_frame(frame, direction)
        with tempfile.TemporaryDirectory() as folder, patch.object(server, 'GeminiLiveLLMService', Provider), patch.object(server, 'load_key', return_value='test-no-key'), patch.object(server, 'settings', return_value=dict(model='fake',voice='fake',prompt='test')), patch.object(server, 'ROOT', Path(folder)):
            with TestClient(server.app) as client:
                with client.websocket_connect('/ws/cantante') as ws:
                    ws.send_json(dict(type='config'))
                    while ws.receive_json()['type'] != 'ready':
                        pass
                    ws.send_bytes(b'\x01\x02' * 320)
                    ws.send_json(dict(type='end_of_speech'))
                    self.assertEqual(ws.receive_bytes(), b'\x00\x10' * 480)
                    self.assertEqual(seen, [('vad_disabled', False), b'\x01\x02' * 320, 'end'])
                    ws.close()
                    for _ in range(100):
                        if not server._busy:
                            break
                        time.sleep(.01)
                self.assertFalse(server._busy)


class ClientWireTests(unittest.IsolatedAsyncioTestCase):
    async def test_late_transcript_does_not_start_a_response_timeout_while_idle(self):
        from pipecat.frames.frames import LLMTextFrame
        from pipecat.processors.frame_processor import FrameProcessor, FrameDirection
        output = server.ClientOutput(AsyncMock())
        output.push_frame = AsyncMock()
        with patch.object(FrameProcessor, 'process_frame', new=AsyncMock()):
            await output.process_frame(LLMTextFrame('transcripción tardía'), FrameDirection.DOWNSTREAM)
        self.assertIsNone(output.waiting_since)

    async def test_restored_wait_has_no_added_thirty_second_close(self):
        output = server.ClientOutput(AsyncMock())
        self.assertFalse(hasattr(output,'check_stall'))
        output.waiting_since=10
        await output.forward_audio(b'\x01\x02')
        self.assertIsNone(output.waiting_since)
        self.assertFalse(output.ws.close.called)


    async def test_audio_is_forwarded_immediately_and_clears_wait(self):
        output = server.ClientOutput(AsyncMock())
        output.waiting_since=10
        await output.forward_audio(b'\x01\x02')
        output.ws.send_bytes.assert_awaited_once_with(b'\x01\x02')
        self.assertIsNone(output.waiting_since)


    async def test_queued_replay_opens_and_closes_activity_without_silence(self):
        sent = []
        class Socket:
            async def send(self, value):
                sent.append(value)
            def __aiter__(self):
                return self
            async def __anext__(self):
                await asyncio.sleep(60)
        class Connection:
            async def __aenter__(self):
                return Socket()
            async def __aexit__(self, *args):
                return False
        voice = VoiceClient({})
        with patch('cantante.streaming.client.connect', return_value=Connection()):
            task = asyncio.create_task(voice._session())
            await asyncio.sleep(.01)
            voice._put(('replay', [b'\x01\x02' * 320], voice._send_epoch))
            await asyncio.sleep(.07)
            voice.shutdown()
            await asyncio.gather(task, return_exceptions=True)
        self.assertEqual([json.loads(v) if isinstance(v, str) else v for v in sent], [dict(type='config'), b'\x01\x02'*320, dict(type='end_of_speech')])

    async def test_cancel_during_handshake_never_opens_audio(self):
        opened = []
        class Connecting:
            async def __aenter__(self):
                await asyncio.sleep(60)
            async def __aexit__(self, *args):
                return False
        voice = VoiceClient({})
        voice._open_audio = lambda: opened.append(True)
        with patch('cantante.streaming.client.connect', return_value=Connecting()):
            task = asyncio.create_task(voice._session())
            await asyncio.sleep(.01)
            voice.shutdown()
            done, _ = await asyncio.wait([task], timeout=.2)
            if not done:
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        self.assertTrue(done)
        self.assertEqual(opened, [])


if __name__ == '__main__':
    unittest.main()
