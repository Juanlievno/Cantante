"""Turn-taking contracts with controlled capture/playback and no API calls."""
from pathlib import Path
from types import SimpleNamespace
from threading import Event
from unittest.mock import Mock
import unittest

from cantante.conversation.gemini_live import VoiceReply
from cantante.face.animator import RuntimeState
from tests import test_gemini_controller as fixtures


class PendingTurnTests(unittest.TestCase):
    setUp = fixtures.GeminiControllerTests.setUp
    controller = fixtures.GeminiControllerTests.controller
    until = fixtures.GeminiControllerTests.until

    def test_full_queue_is_explicit_and_capture_errors_do_not_cut_playback(self):
        c, playback = self.controller(lambda source, history, output, **kw: VoiceReply(str(source), 'respuesta'))
        c.submit_text('uno')
        self.until(c, lambda s: s.state == RuntimeState.SPEAKING)
        c._capture.start = Mock(side_effect=ValueError('Micrófono desconectado'))
        c.press()
        self.assertTrue(playback.playing)
        self.assertIn('desconectado', c.tick(200).error)
        c.submit_text('dos'); c.submit_text('tres'); c.submit_text('cuatro')
        with self.assertRaisesRegex(ValueError, '3 intervenciones'):
            c.submit_text('cinco')
        with self.assertRaisesRegex(ValueError, '3 intervenciones'):
            c.press()
        self.assertTrue(playback.playing)

    def test_runtime_preserves_personality_and_adds_show_rules_to_provider(self):
        from cantante.desktop.runtime import Runtime
        from cantante.conversation.credentials import save_key
        save_key(self.root, 'fake-test-key')
        project = SimpleNamespace(root=self.root, settings={'system_prompt': 'Personalidad original de prueba.'})
        runtime = Runtime(project)
        self.addCleanup(runtime.close)
        setup = runtime.gemini_client()._setup()
        prompt = setup['setup']['systemInstruction']['parts'][0]['text']
        self.assertTrue(prompt.startswith('Personalidad original de prueba.'))
        self.assertIn('La mención de la señal', prompt)
        self.assertIn('[ESPERAR]', prompt)
        self.assertEqual(project.settings['system_prompt'], 'Personalidad original de prueba.')

    def test_recording_does_not_stop_speech_and_sends_once_after_playback(self):
        received = []
        def respond(source, history, output, **kw):
            received.append((source, history))
            return VoiceReply(str(source), 'Respuesta ' + str(len(received)))
        c, playback = self.controller(respond)
        c.submit_text('primera')
        self.until(c, lambda s: s.state == RuntimeState.SPEAKING)
        c.press()
        self.assertTrue(playback.playing, 'PTT must not cut the previous response')
        snap = c.tick(200)
        self.assertIn('GRABANDO', snap.status)
        self.assertGreater(snap.audio_level, 0)
        c.release()
        self.assertIn('PENDIENTE', c.tick(210).status)
        self.assertEqual(len(received), 1)
        playback.stop()
        self.until(c, lambda s: len(playback.starts) == 2)
        self.assertEqual(len(received), 2)
        self.assertEqual([t.content for t in received[1][1]], ['primera', 'Respuesta 1'])

    def test_finishing_speech_while_recording_waits_for_release(self):
        received = []
        def respond(source, history, output, **kw):
            received.append(source)
            return VoiceReply('hola', 'respuesta')
        c, playback = self.controller(respond)
        c.submit_text('hola')
        self.until(c, lambda s: s.state == RuntimeState.SPEAKING)
        c.press(); playback.stop()
        self.assertEqual(c.tick(200).state, RuntimeState.LISTENING)
        self.assertEqual(len(received), 1)
        c.release()
        self.until(c, lambda s: len(playback.starts) == 2)

    def test_queue_keeps_order_and_interrupt_discards_pending_and_capture(self):
        received = []
        def respond(source, history, output, **kw):
            received.append(source)
            return VoiceReply(str(source), 'respuesta')
        c, playback = self.controller(respond)
        c.submit_text('uno')
        self.until(c, lambda s: s.state == RuntimeState.SPEAKING)
        c.submit_text('dos'); c.submit_text('tres')
        self.assertTrue(playback.playing)
        playback.stop()
        self.until(c, lambda s: len(playback.starts) == 2)
        self.assertEqual(received, ['uno', 'dos'])
        c._capture.stop = Mock(return_value=self.root / 'discard.wav')
        c.press(); c.interrupt()
        c._capture.stop.assert_called_once()
        self.assertFalse(playback.playing)
        for _ in range(5): c.tick(200)
        self.assertEqual(c.state, RuntimeState.IDLE)
        self.assertEqual(received, ['uno', 'dos'])

    def test_press_during_generation_does_not_cancel_inflight_turn(self):
        started, finish = Event(), Event()
        cancellations = []
        def respond(source, history, output, *, cancelled):
            started.set(); finish.wait(1)
            cancellations.append(cancelled())
            return VoiceReply('hola', 'respuesta')
        c, playback = self.controller(respond)
        c.submit_text('uno'); self.assertTrue(started.wait(1))
        generation = c.generation
        c.press(); c.release()
        self.assertEqual(c.generation, generation)
        finish.set()
        self.until(c, lambda s: s.state == RuntimeState.SPEAKING)
        self.assertEqual(len(playback.starts), 1)
        self.assertEqual(cancellations, [False])

    def test_wait_marker_is_silent_and_remains_in_context_for_cue(self):
        histories = []
        def respond(source, history, output, **kw):
            histories.append(history)
            return VoiceReply(str(source), '[ESPERAR]' if len(histories) == 1 else 'Buenas noches, público.')
        c, playback = self.controller(respond)
        c.submit_text('Prepara el saludo y espera Synthia adelante')
        self.until(c, lambda s: s.status == 'ESPERANDO SEÑAL')
        self.assertFalse(playback.starts)
        c.submit_text('Synthia adelante')
        self.until(c, lambda s: s.state == RuntimeState.SPEAKING)
        self.assertEqual(histories[1][0].content, 'Prepara el saludo y espera Synthia adelante')
        self.assertEqual(len(playback.starts), 1)
