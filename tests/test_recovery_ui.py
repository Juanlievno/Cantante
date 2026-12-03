"""Recovery controls use the real Qt window and actual conversation controller."""
from unittest.mock import patch
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from cantante.conversation.gemini_live import VoiceReply
from cantante.face.animator import RuntimeState
from tests import test_qt_integration as qt
from tests import test_gemini_controller as voice
import unittest

class RecoveryUiTests(unittest.TestCase):
    setUp = qt.QtIntegrationTests.setUp
    tearDown = qt.QtIntegrationTests.tearDown
    controller = voice.GeminiControllerTests.controller
    until = voice.GeminiControllerTests.until

    def pause(self):
        self.window.timer.stop()
        calls = []
        def respond(source, history, output, **kwargs):
            calls.append(source)
            if len(calls) == 1: raise ValueError('Timeout simulado')
            return VoiceReply(str(source), 'respuesta recuperada')
        c, playback = self.controller(respond)
        self.window.runtime.conversation = c
        c.submit_text('primera'); c.submit_text('segunda')
        self.until(c, lambda s: bool(s.error))
        self.window.tick(); qt.APP.processEvents()
        return c, playback, calls

    def test_recovery_buttons_retry_and_hide_after_success(self):
        c, playback, calls = self.pause()
        self.assertTrue(self.window.ui.recoveryGroup.isVisible())
        self.assertIn('PAUSADA', self.window.ui.runtimeLabel.text())
        QTest.mouseClick(self.window.ui.retryTurnButton, Qt.MouseButton.LeftButton)
        self.until(c, lambda s: s.state == RuntimeState.SPEAKING)
        self.window.tick()
        self.assertFalse(self.window.ui.recoveryGroup.isVisible())
        self.assertEqual(calls, ['primera', 'primera'])

    def test_discard_button_continues_with_second_turn(self):
        c, playback, calls = self.pause()
        QTest.mouseClick(self.window.ui.discardTurnButton, Qt.MouseButton.LeftButton)
        self.until(c, lambda s: s.state == RuntimeState.SPEAKING)
        self.assertEqual(calls, ['primera', 'segunda'])

    def test_settings_cannot_silently_destroy_recoverable_turn(self):
        c, playback, calls = self.pause()
        for combo in (self.window.ui.micCombo, self.window.ui.showCombo, self.window.ui.outputCombo):
            combo.clear(); combo.addItem('Predeterminado', 'default')
        with self.assertRaises(ValueError):
            self.window.conversation_panel.save()
        with self.assertRaises(ValueError):
            self.window.apply_audio()
        self.assertTrue(c.has_failed_turn)
