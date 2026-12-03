"""Failure recovery contracts: actual controller, synthetic backend only."""
from threading import Event
from unittest.mock import Mock
import unittest
from cantante.conversation.gemini_live import VoiceReply
from cantante.face.animator import RuntimeState
from tests import test_gemini_controller as fixtures

class RecoveryTests(unittest.TestCase):
    setUp = fixtures.GeminiControllerTests.setUp
    controller = fixtures.GeminiControllerTests.controller
    until = fixtures.GeminiControllerTests.until

    def test_failed_recording_reuses_the_same_file_without_recording_again(self):
        paths = []
        def respond(source, history, output, **kwargs):
            paths.append(source)
            if len(paths) == 1: raise ValueError('Timeout simulado')
            self.assertEqual(source.read_bytes(), b'captura de prueba')
            return VoiceReply('mi frase', 'respuesta')
        c, playback = self.controller(respond)
        recorded = []
        def capture(path):
            path.write_bytes(b'captura de prueba'); recorded.append(path)
        c._capture.start = capture
        c._capture.stop = lambda: recorded[-1]
        c.press(); c.release()
        self.until(c, lambda s: bool(s.error))
        self.assertTrue(recorded[0].exists())
        c.retry_failed()
        self.until(c, lambda s: s.state == RuntimeState.SPEAKING)
        self.assertEqual(len(recorded), 1)
        self.assertEqual(paths, [recorded[0], recorded[0]])

    def failed_with_queue(self):
        entered, fail = Event(), Event()
        calls = []
        def respond(source, history, output, **kwargs):
            calls.append((source, tuple(t.content for t in history)))
            if len(calls) == 1:
                entered.set(); fail.wait(1)
                raise ValueError('Timeout simulado')
            return VoiceReply(str(source), 'respuesta de ' + str(source))
        c, playback = self.controller(respond)
        c.submit_text('primera frase'); self.assertTrue(entered.wait(1))
        c.submit_text('segunda frase'); fail.set()
        self.until(c, lambda s: bool(s.error))
        return c, playback, calls

    def test_failed_turn_blocks_queue_then_retry_restores_order_and_context(self):
        c, playback, calls = self.failed_with_queue()
        for _ in range(10): c.tick(200)
        self.assertEqual(len(calls), 1, 'A failed turn must block subsequent requests')
        self.assertTrue(getattr(c, 'has_failed_turn', False), 'Failed turn was not retained')
        self.assertIn('PAUSADA', c.tick(210).status)
        c.retry_failed()
        self.until(c, lambda s: s.state == RuntimeState.SPEAKING)
        self.assertEqual([source for source, history in calls], ['primera frase', 'primera frase'])
        playback.stop()
        self.until(c, lambda s: len(playback.starts) == 2)
        self.assertEqual(calls[-1], ('segunda frase', ('primera frase', 'respuesta de primera frase')))
        self.assertFalse(c.has_failed_turn)

    def test_discard_advances_once_without_inventing_failed_context(self):
        c, playback, calls = self.failed_with_queue()
        self.assertEqual(len(calls), 1, 'Queue advanced before explicit discard')
        self.assertTrue(getattr(c, 'has_failed_turn', False), 'Missing recoverable turn')
        c.discard_failed()
        self.until(c, lambda s: s.state == RuntimeState.SPEAKING)
        self.assertEqual(calls[-1], ('segunda frase', ()))
        c.discard_failed()
        self.assertEqual(len(calls), 2)

    def test_interrupt_discards_failed_turn_and_waiting_queue(self):
        c, playback, calls = self.failed_with_queue()
        self.assertEqual(len(calls), 1)
        self.assertTrue(getattr(c, 'has_failed_turn', False), 'Missing recoverable turn')
        c.interrupt()
        c.retry_failed()
        for _ in range(10): c.tick(200)
        self.assertFalse(c.has_failed_turn)
        self.assertEqual(len(calls), 1)

    def test_playback_failure_retry_does_not_call_provider_again(self):
        calls = []
        def respond(source, history, output, **kw):
            calls.append(source)
            return VoiceReply(str(source), 'respuesta')
        c, playback = self.controller(respond)
        original = playback.start
        playback.start = Mock(side_effect=ValueError('Salida desconectada'))
        c.submit_text('primera')
        self.until(c, lambda s: bool(s.error))
        self.assertTrue(getattr(c, 'has_failed_turn', False), 'Playback failure must preserve the response')
        playback.start = original
        c.retry_failed()
        self.until(c, lambda s: s.state == RuntimeState.SPEAKING)
        self.assertEqual(calls, ['primera'])
