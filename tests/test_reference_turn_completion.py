import asyncio
import unittest
from unittest.mock import AsyncMock, patch


class TurnCompletion(unittest.IsolatedAsyncioTestCase):
    async def test_ptt_end_reaches_google_after_ordered_audio(self):
        from cantante.streaming.live_service import CantanteLiveService, AudioStreamEndFrame
        from pipecat.frames.frames import InputAudioRawFrame
        from pipecat.processors.frame_processor import FrameDirection
        service = CantanteLiveService(api_key='test')
        service._session = AsyncMock()
        service._ready_for_realtime_input = True
        await service._send_user_audio(InputAudioRawFrame(audio=b'\x01\x00'*320, sample_rate=16000, num_channels=1))
        await service.process_frame(AudioStreamEndFrame(), FrameDirection.DOWNSTREAM)
        calls = service._session.send_realtime_input.call_args_list
        self.assertIn('audio', calls[0].kwargs)
        self.assertEqual(calls[1].kwargs, {'audio_stream_end': True})

    async def test_google_completed_silent_turn_still_releases_queue(self):
        from cantante.streaming.live_service import CantanteLiveService
        from pipecat.frames.frames import LLMFullResponseEndFrame
        service = CantanteLiveService(api_key='test')
        service._bot_is_responding = False
        service.push_frame = AsyncMock()
        await service._handle_msg_turn_complete(None)
        self.assertTrue(any(isinstance(c.args[0], LLMFullResponseEndFrame) for c in service.push_frame.call_args_list))

    async def test_provider_interruption_ends_native_queue_wait(self):
        from cantante.streaming.client import VoiceClient
        voice = VoiceClient({})
        voice.outgoing = asyncio.Queue()
        voice._command({'type': 'text', 'text': 'primera'})
        voice.outgoing.get_nowait()
        voice._command({'type': 'text', 'text': 'segunda'})
        voice._handle_server_event({'type': 'interrupted'})
        voice._advance_turns()
        self.assertEqual(voice.outgoing.get_nowait(), {'type': 'text', 'text': 'segunda'})

    async def test_empty_click_does_not_reserve_a_response_forever(self):
        from cantante.streaming.client import VoiceClient
        voice = VoiceClient({})
        voice.outgoing = asyncio.Queue()
        voice._command({'type': 'ptt_start'})
        voice._command({'type': 'ptt_end'})
        voice._command({'type': 'text', 'text': 'hola'})
        self.assertEqual(voice.outgoing.get_nowait(), {'type': 'text', 'text': 'hola'})

    async def test_new_response_does_not_reuse_previous_interruption_end(self):
        from cantante.streaming.client import VoiceClient
        voice = VoiceClient({})
        voice.outgoing = asyncio.Queue()
        voice._command({'type': 'text', 'text': 'primera'})
        voice.outgoing.get_nowait()
        voice._handle_server_event({'type': 'interrupted'})
        voice._handle_server_event({'type': 'turn_start'})
        voice._command({'type': 'text', 'text': 'segunda'})
        voice._advance_turns()
        self.assertTrue(voice.outgoing.empty())
