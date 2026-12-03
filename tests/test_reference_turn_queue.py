import asyncio
import time
import unittest
from unittest.mock import patch
import json

from cantante.streaming.client import VoiceClient


class TurnQueueTests(unittest.IsolatedAsyncioTestCase):
    def voice(self):
        voice = VoiceClient({})
        voice.outgoing = asyncio.Queue(maxsize=100)
        return voice

    def test_press_to_talk_preserves_playing_response(self):
        voice = self.voice()
        voice._command({'type': 'text', 'text': 'primera'})
        voice.outgoing.get_nowait()
        voice.playback.push(b'\x01\x00' * 100)
        voice._command({'type': 'ptt_start'})
        self.assertEqual(voice.playback.pending_bytes, 200)
        self.assertTrue(voice.outgoing.empty(), 'PTT no debe enviar interrupt')

    def test_recording_waits_for_provider_and_actual_playback(self):
        voice = self.voice()
        voice._command({'type': 'text', 'text': 'primera'})
        voice.outgoing.get_nowait()
        voice._command({'type': 'ptt_start'})
        voice._input_pcm(b'\x03\x00' * 320)
        voice._command({'type': 'ptt_end'})
        self.assertTrue(voice.outgoing.empty())
        voice._response_done = True
        voice.playback.push(b'\x01\x00' * 100)
        voice._advance_turns()
        self.assertTrue(voice.outgoing.empty(), 'turn_end no significa altavoz vacío')
        voice.playback.read(100)
        voice._output_until = time.monotonic() + 1
        voice._advance_turns()
        self.assertTrue(voice.outgoing.empty(), 'Debe respetar el búfer DAC')
        voice._output_until = 0
        voice._advance_turns()
        replay = voice.outgoing.get_nowait()
        self.assertEqual(replay[0], 'replay')
        self.assertEqual(replay[1][0], b'\x03\x00' * 320)

    def test_fifo_text_and_audio_do_not_merge_turns(self):
        voice = self.voice()
        voice._command({'type': 'text', 'text': 'primera'})
        voice.outgoing.get_nowait()
        voice._command({'type': 'text', 'text': 'segunda'})
        voice._command({'type': 'ptt_start'})
        voice._input_pcm(b'\x03\x00' * 320)
        voice._command({'type': 'ptt_end'})
        voice._response_done = True
        voice._advance_turns()
        self.assertEqual(voice.outgoing.get_nowait(), {'type': 'text', 'text': 'segunda'})
        voice._advance_turns()
        self.assertTrue(voice.outgoing.empty())
        voice._response_done = True
        voice._advance_turns()
        self.assertEqual(voice.outgoing.get_nowait()[0], 'replay')

    def test_idle_ptt_streams_without_waiting_for_release(self):
        voice = self.voice()
        voice._command({'type': 'ptt_start'})
        self.assertTrue(voice.outgoing.empty())
        voice._input_pcm(b'\x01\x00' * 320)
        self.assertEqual(voice.outgoing.get_nowait(), b'\x01\x00' * 320)

    def test_interrupt_explicitly_clears_pending_turns(self):
        voice = self.voice()
        voice._command({'type': 'text', 'text': 'primera'})
        voice.outgoing.get_nowait()
        voice._command({'type': 'text', 'text': 'segunda'})
        voice._command({'type': 'interrupt'})
        self.assertEqual(voice.outgoing.get_nowait(), {'type': 'interrupt'})
        voice._response_done = True
        voice._advance_turns()
        self.assertTrue(voice.outgoing.empty())

    def test_queue_limit_rejects_whole_recording_without_losing_older_turns(self):
        voice = self.voice()
        voice._command({'type': 'text', 'text': 'primera'})
        voice.outgoing.get_nowait()
        for text in ('a', 'b', 'c'):
            voice._command({'type': 'text', 'text': text})
        voice._command({'type': 'ptt_start'})
        voice._input_pcm(b'\x03\x00' * 320)
        voice._command({'type': 'ptt_end'})
        self.assertEqual(len(voice._pending), 3)
        self.assertTrue(voice.outgoing.empty())

    def test_overlong_queued_recording_does_not_send_truncated_speech(self):
        voice = self.voice()
        voice._command({'type': 'text', 'text': 'primera'})
        voice.outgoing.get_nowait()
        voice._command({'type': 'ptt_start'})
        voice._input_pcm(bytes(32000 * 31))
        voice._command({'type': 'ptt_end'})
        self.assertFalse(voice._pending)
        self.assertTrue(voice.outgoing.empty())

    def test_late_microphone_callback_cannot_bypass_queue_after_release(self):
        voice = self.voice()
        voice._command({'type': 'text', 'text': 'primera'})
        voice.outgoing.get_nowait()
        voice._command({'type': 'ptt_start'})
        serial = voice._capture_serial
        voice._input_pcm(b'\x03\x00' * 320, serial)
        voice._command({'type': 'ptt_end'})
        voice._input_pcm(b'\x04\x00' * 320, serial)
        self.assertTrue(voice.outgoing.empty())

    def test_new_queued_recording_does_not_starve_previous_silence_tail(self):
        voice = self.voice()
        voice._command({'type': 'ptt_start'})
        voice._input_pcm(b'\x01\x00' * 320)
        voice.outgoing.get_nowait()
        voice._command({'type': 'ptt_end'})
        self.assertTrue(voice.outgoing.empty(), 'El cierre debe esperar al último PCM')
        voice._command({'type': 'ptt_start'})
        voice._input_pcm(b'\x03\x00' * 320)
        for _ in range(33):
            voice._advance_turns()
        silence = []
        while not voice.outgoing.empty():
            silence.append(voice.outgoing.get_nowait())
        self.assertEqual(silence, [bytes(640)] * 33 + [{'type': 'end_of_speech'}])

    async def test_session_replays_audio_only_after_previous_output_drains(self):
        class Socket:
            def __init__(self):
                self.incoming = asyncio.Queue()
                self.sent = []
            async def send(self, value):
                self.sent.append(value if isinstance(value, bytes) else json.loads(value))
            def __aiter__(self):
                return self
            async def __anext__(self):
                return await self.incoming.get()
        socket = Socket()
        class Connection:
            async def __aenter__(self):
                return socket
            async def __aexit__(self, *args):
                return False
        async def until(predicate):
            async with asyncio.timeout(2):
                while not predicate():
                    await asyncio.sleep(.005)
        voice = VoiceClient({})
        voice._open_audio = lambda: None
        with patch('cantante.streaming.client.connect', return_value=Connection()):
            task = asyncio.create_task(voice._session())
            try:
                await until(lambda: socket.sent)
                voice._command({'type': 'text', 'text': 'primera'})
                await until(lambda: len(socket.sent) == 2)
                await socket.incoming.put(b'\x01\x00' * 100)
                await until(lambda: voice.playback.pending_bytes)
                voice._command({'type': 'ptt_start'})
                voice._input_pcm(b'\x03\x00' * 320)
                voice._command({'type': 'ptt_end'})
                await socket.incoming.put(json.dumps({'type': 'turn_end'}))
                await asyncio.sleep(.06)
                self.assertEqual(len(socket.sent), 2)
                voice._output_until = time.monotonic() + .05
                voice.playback.read(100)
                await until(lambda: {'type': 'end_of_speech'} in socket.sent)
                self.assertEqual(socket.sent[2], b'\x03\x00' * 320)
                self.assertNotIn({'type': 'interrupt'}, socket.sent)
                self.assertEqual(sum(isinstance(x, bytes) for x in socket.sent), 34)
            finally:
                voice.shutdown()
                await asyncio.gather(task, return_exceptions=True)


if __name__ == '__main__':
    unittest.main()
