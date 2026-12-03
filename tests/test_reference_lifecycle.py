import asyncio
import unittest
from unittest.mock import patch, AsyncMock

class Lifecycle(unittest.IsolatedAsyncioTestCase):
    async def test_sender_failure_is_visible_and_closes_session(self):
        from cantante.streaming.client import VoiceClient
        seen = []
        class Socket:
            count = 0
            async def send(self, value):
                self.count += 1
                if self.count > 1:
                    raise OSError('conexión de prueba perdida')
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
        voice.event.connect(seen.append)
        with patch('cantante.streaming.client.connect', return_value=Connection()):
            task = asyncio.create_task(voice._session())
            await asyncio.sleep(.01)
            voice._command({'type': 'text', 'text': 'hola'})
            done, _ = await asyncio.wait([task], timeout=.15)
            if not done:
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            self.assertTrue(done, 'Un emisor caído no debe dejar la cola esperando')
            self.assertTrue(any(e['type'] == 'error' and 'perdida' in e['message'] for e in seen))

    async def test_cancel_during_handshake_finishes_without_opening_audio(self):
        from cantante.streaming.client import VoiceClient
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
            done, _ = await asyncio.wait([task], timeout=.15)
            if not done:
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            self.assertTrue(done, 'Cancelar conexión debe terminar sin esperar handshake')
            self.assertEqual(opened, [])

    async def test_new_response_releases_interrupt_latch(self):
        from cantante.streaming.server import ClientOutput
        from pipecat.frames.frames import LLMFullResponseStartFrame
        from pipecat.processors.frame_processor import FrameProcessor, FrameDirection
        output = ClientOutput(AsyncMock())
        output.suppressed = True
        output.push_frame = AsyncMock()
        with patch.object(FrameProcessor, 'process_frame', new=AsyncMock()):
            await output.process_frame(LLMFullResponseStartFrame(), FrameDirection.DOWNSTREAM)
        self.assertFalse(output.suppressed)

if __name__ == '__main__':
    unittest.main()
