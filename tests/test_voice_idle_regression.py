"""Real local pipeline, accelerated idle limit, simulated Gemini only."""
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from pipecat.processors.frame_processor import FrameProcessor, FrameDirection
from pipecat.frames.frames import (LLMContextFrame, InputAudioRawFrame, OutputAudioRawFrame,
                                   TranscriptionFrame, LLMFullResponseEndFrame)
from cantante.streaming import server
from cantante.streaming.live_service import AudioStreamEndFrame


class IdleSessionTests(unittest.TestCase):
    def test_idle_session_stays_open_and_next_voice_turn_is_transcribed(self):
        workers = []
        audio = []
        real_worker = server.PipelineWorker

        def worker(*args, **kwargs):
            # Accelerate the dependency default only when the app hasn't
            # explicitly disabled it. Exercise cancellation, not source text.
            kwargs.setdefault('idle_timeout_secs', .05)
            value = real_worker(*args, **kwargs)
            workers.append(value)
            return value

        class Provider(FrameProcessor):
            Settings = staticmethod(lambda **kwargs: kwargs)

            def __init__(self, **kwargs):
                super().__init__()
                self._ready_for_realtime_input = False

            async def process_frame(self, frame, direction):
                await super().process_frame(frame, direction)
                if isinstance(frame, LLMContextFrame):
                    self._ready_for_realtime_input = True
                elif isinstance(frame, InputAudioRawFrame):
                    audio.append(frame.audio)
                elif isinstance(frame, AudioStreamEndFrame):
                    await self.push_frame(TranscriptionFrame('frase de prueba', 'user', ''), FrameDirection.UPSTREAM)
                    await self.push_frame(OutputAudioRawFrame(audio=b'\x00\x10' * 480,
                                                              sample_rate=24000, num_channels=1))
                    await self.push_frame(LLMFullResponseEndFrame())
                else:
                    await self.push_frame(frame, direction)

        with tempfile.TemporaryDirectory() as folder, \
             patch.object(server, 'ROOT', Path(folder)), \
             patch.object(server, 'load_key', return_value='test-no-key'), \
             patch.object(server, 'settings', return_value=dict(model='fake', voice='fake', prompt='test')), \
             patch.object(server, 'PipelineWorker', side_effect=worker), \
             patch.object(server, 'GeminiLiveLLMService', Provider), TestClient(server.app) as client:
            with client.websocket_connect('/ws/cantante') as ws:
                ws.send_json({'type': 'config'})
                while ws.receive_json()['type'] != 'ready':
                    pass
                time.sleep(.25)
                self.assertFalse(workers[0].has_finished(), 'La pausa no debe cerrar el motor local')
                ws.send_bytes(b'\x01\x02' * 320)
                ws.send_json({'type': 'end_of_speech'})
                self.assertEqual(ws.receive_bytes(), b'\x00\x10' * 480)
                event = ws.receive_json()
                self.assertEqual(event['type'], 'transcript')
                self.assertEqual(event['role'], 'user')
                self.assertEqual(event['text'], 'frase de prueba')
                self.assertEqual(audio, [b'\x01\x02' * 320])
                ws.close()
                for _ in range(100):
                    if not server._busy:
                        break
                    time.sleep(.01)
            self.assertFalse(server._busy, 'Cerrar sigue liberando la sesión')
