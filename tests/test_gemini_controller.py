from pathlib import Path
import tempfile
from threading import Event
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from cantante.conversation.controller import ConversationController
from cantante.conversation.credentials import save_key, load_key
from cantante.conversation.gemini_live import VoiceReply
from cantante.desktop.runtime import Runtime
from cantante.face.animator import FaceAnimator, RuntimeState
from tests.test_runtime import Playback


class GeminiControllerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def controller(self, respond):
        def forbidden(*args):
            self.fail('Gemini no debe llamar Vosk, Groq ni Edge TTS')
        capture = SimpleNamespace(start=lambda p: None, stop=lambda: self.root / 'mic.wav')
        playback = Playback()
        c = ConversationController(capture=capture, stt=SimpleNamespace(transcribe=forbidden),
            llama_server=None, llama_client=SimpleNamespace(reply=forbidden),
            tts=SimpleNamespace(synthesize=forbidden), playback=playback, envelope=lambda p: [0.2, 0.8],
            animator=FaceAnimator(), work_root=self.root, voice_client=SimpleNamespace(respond=respond))
        self.addCleanup(c.close)
        return c, playback

    def until(self, c, condition):
        end = time.monotonic() + 2
        while time.monotonic() < end:
            snap = c.tick(200)
            if condition(snap):
                return snap
            time.sleep(0.005)
        self.fail('Transición Gemini no llegó')

    def test_ptt_native_voice_animates_and_retains_six_exchanges(self):
        received = []
        def respond(source, history, output, **kw):
            received.append((source, history))
            output.write_bytes(b'simulated-audio')
            return VoiceReply('Te dije hola', 'Te escucho')
        c, playback = self.controller(respond)
        for _ in range(8):
            c.press(); c.release()
            snap = self.until(c, lambda s: s.state == RuntimeState.SPEAKING)
            self.assertEqual(snap.face.mouth, 'open')
            self.assertEqual(c.last_user, 'Te dije hola')
            self.assertEqual(c.last_answer, 'Te escucho')
            playback.stop(); c.tick(250)
        self.assertIsInstance(received[0][0], Path)
        self.assertEqual(len(received[-1][1]), 12)
        self.assertEqual(len(c._history), 12)

    def test_quota_failure_returns_idle_without_fallback(self):
        def respond(*args, **kw):
            raise ValueError('Cuota agotada')
        c, playback = self.controller(respond)
        c.submit_text('Hola')
        snap = self.until(c, lambda s: s.error)
        self.assertEqual(snap.state, RuntimeState.IDLE)
        self.assertEqual(snap.error, 'Cuota agotada')
        self.assertFalse(playback.starts)

    def test_interrupted_request_observes_cancellation_and_cannot_play_late(self):
        started, stopped = Event(), Event()
        def respond(source, history, output, *, cancelled):
            started.set()
            deadline = time.monotonic() + 1
            while not cancelled() and time.monotonic() < deadline:
                time.sleep(0.005)
            stopped.set()
            return VoiceReply('Hola', 'Tarde')
        c, playback = self.controller(respond)
        c.submit_text('Hola')
        self.assertTrue(started.wait(1))
        c.interrupt()
        self.assertTrue(stopped.wait(1))
        c.close(); c.tick(200)
        self.assertFalse(playback.starts)

    def test_gemini_runtime_has_no_dependency_on_groq_key_or_tts(self):
        save_key(self.root, 'fake-local-key')
        backend = SimpleNamespace(recorder=lambda *args: object(), playback=lambda *args: Playback())
        project = SimpleNamespace(root=self.root, settings={'conversation_provider': 'gemini'})
        runtime = Runtime(project, backend)
        self.addCleanup(runtime.close)
        with patch('cantante.llm.client.GroqClient', side_effect=AssertionError('Groq constructed')), \
             patch('cantante.speech.tts.NaturalTTS', side_effect=AssertionError('TTS constructed')):
            c = runtime.ensure_conversation()
        self.assertTrue(c.is_streaming)
        self.assertIsNone(c.client)  # Creating the adapter never opens microphone or Google.

    def test_credentials_stay_separate_and_can_be_replaced(self):
        save_key(self.root, 'first-fake-key')
        self.assertEqual(load_key(self.root), 'first-fake-key')
        save_key(self.root, 'second-fake-key')
        self.assertEqual(load_key(self.root), 'second-fake-key')
        self.assertFalse((self.root / 'config/user-settings.json').exists())
        self.assertEqual(list((self.root / 'config').glob('*.tmp')), [])
        with self.assertRaises(ValueError):
            save_key(self.root, 'key\nwith-newline')
        self.assertEqual(load_key(self.root), 'second-fake-key')
