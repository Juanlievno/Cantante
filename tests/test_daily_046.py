"""The daily window works offline through the existing Runtime boundary."""
from types import SimpleNamespace
from unittest.mock import patch
import unittest

from PySide6.QtCore import Qt, QEvent
from PySide6.QtGui import QKeyEvent
from PySide6.QtTest import QTest
from tests import test_qt_integration as qt
from cantante.face.animator import RuntimeState


class DailyWindowTests(unittest.TestCase):
    tearDown = qt.QtIntegrationTests.tearDown

    def setUp(self):
        qt.QtIntegrationTests.setUp(self)
        self.window.timer.stop()
        self.window.ui.modeCombo.setCurrentIndex(self.window.ui.modeCombo.findData('conversation'))
        self.window.daily.settings_button.setChecked(False)

    def enable_input(self):
        self.window.ui.talkButton.setEnabled(True)
        self.window.ui.messageEdit.setEnabled(True)

    def test_daily_controls_are_visible_and_configuration_is_reversible(self):
        ui = self.window.ui
        self.assertFalse(ui.tabs.isVisible())
        self.assertTrue(ui.talkButton.isVisible())
        self.assertTrue(ui.messageEdit.isVisible())
        self.assertIsNone(self.window.runtime.conversation)
        QTest.mouseClick(ui.settingsButton, Qt.MouseButton.LeftButton)
        self.assertTrue(ui.tabs.isVisible())
        QTest.mouseClick(ui.settingsButton, Qt.MouseButton.LeftButton)
        self.assertFalse(ui.tabs.isVisible())

    def test_connect_disconnect_uses_one_runtime_session(self):
        with patch.object(self.window.runtime, 'connect_conversation', create=True) as connect:
            QTest.mouseClick(self.window.ui.connectVoiceButton, Qt.MouseButton.LeftButton)
            connect.assert_called_once()
        self.window.runtime.conversation = SimpleNamespace(ready=True, state=RuntimeState.IDLE)
        with patch.object(self.window.runtime, 'reset_conversation') as close:
            QTest.mouseClick(self.window.ui.connectVoiceButton, Qt.MouseButton.LeftButton)
            close.assert_called_once()
        self.window.runtime.conversation = None

    def test_space_records_once_and_does_not_capture_text_editing(self):
        self.enable_input()
        with patch.object(self.window.runtime, 'press') as press, patch.object(self.window.runtime, 'release') as release:
            self.window.widget.setFocus()
            QTest.keyPress(self.window.widget, Qt.Key.Key_Space)
            qt.APP.sendEvent(self.window.widget, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Space,
                                                         Qt.KeyboardModifier.NoModifier, ' ', True))
            QTest.keyRelease(self.window.widget, Qt.Key.Key_Space)
            self.assertEqual(press.call_count, 1)
            self.assertEqual(release.call_count, 1)
            self.window.ui.messageEdit.setFocus()
            QTest.keyClick(self.window.ui.messageEdit, Qt.Key.Key_Space)
            self.assertEqual(self.window.ui.messageEdit.text(), ' ')
            self.assertEqual(press.call_count, 1)

    def test_losing_window_releases_ptt(self):
        self.enable_input()
        with patch.object(self.window.runtime, 'press'), patch.object(self.window.runtime, 'release') as release:
            QTest.keyPress(self.window.widget, Qt.Key.Key_Space)
            qt.APP.sendEvent(self.window.widget, QEvent(QEvent.Type.WindowDeactivate))
            QTest.keyRelease(self.window.widget, Qt.Key.Key_Space)
            self.assertEqual(release.call_count, 1)

    def test_state_change_does_not_reset_or_interrupt_conversation(self):
        with patch.object(self.window.runtime, 'reset_conversation') as reset, patch.object(self.window, 'interrupt') as interrupt:
            combo = self.window.ui.liveStateCombo
            if combo.count() > 1:
                combo.setCurrentIndex(1 if combo.currentIndex() != 1 else 0)
            reset.assert_not_called()
            interrupt.assert_not_called()

    def test_mouse_ptt_releases_on_deactivation_only_once(self):
        self.enable_input()
        with patch.object(self.window.runtime, 'press') as press, patch.object(self.window.runtime, 'release') as release:
            QTest.mousePress(self.window.ui.talkButton, Qt.MouseButton.LeftButton)
            qt.APP.sendEvent(self.window.widget, QEvent(QEvent.Type.WindowDeactivate))
            QTest.mouseRelease(self.window.ui.talkButton, Qt.MouseButton.LeftButton)
            press.assert_called_once()
            release.assert_called_once()

    def test_ptt_stays_disabled_in_show_but_connection_can_be_closed(self):
        ui = self.window.ui
        self.assertFalse(ui.talkButton.isEnabled())
        with patch.object(self.window.runtime, 'conversation', SimpleNamespace(ready=False,_busy=True)):
            self.window.daily.poll()
            self.assertFalse(ui.talkButton.isEnabled())
            self.assertEqual(ui.connectVoiceButton.text(), 'Cancelar conexión')
        with patch.object(self.window.runtime, 'conversation', SimpleNamespace(ready=True, latency=1.25)):
            self.window.daily.poll()
            self.assertTrue(ui.talkButton.isEnabled())
            self.assertEqual(ui.latencyLabel.text(), 'Respuesta: 1.25 s')
            with patch.object(self.window.runtime, 'mode', 'show'):
                self.window.daily.poll()
                self.assertFalse(ui.talkButton.isEnabled())
                self.assertTrue(ui.connectVoiceButton.isEnabled())
                self.assertEqual(ui.connectVoiceButton.text(), 'Desconectar voz')

    def test_diagnostic_uses_streaming_connection_not_old_client(self):
        self.window.ui.geminiKeyEdit.setText('fake-test-key')
        with patch.object(self.window.runtime, 'connect_conversation', create=True) as connect:
            self.window.conversation_panel.test()
            connect.assert_called_once()

    def test_missing_microphone_disables_ptt_but_keeps_text(self):
        with patch.object(self.window.runtime, 'conversation', SimpleNamespace(ready=True,input_ready=False)):
            self.window.daily.poll()
            self.assertFalse(self.window.ui.talkButton.isEnabled())
            self.assertTrue(self.window.ui.sendButton.isEnabled())

    def test_rejected_audio_close_keeps_window_live_for_retry(self):
        self.window.timer.start(33)
        with patch.object(self.window.runtime,'close',side_effect=[RuntimeError('audio ocupado'),None]):
            self.window.widget.close()
            qt.APP.processEvents()
            self.assertFalse(self.window._closed)
            self.assertTrue(self.window.widget.isVisible())
            self.assertTrue(self.window.timer.isActive())
            self.window.widget.close()
            qt.APP.processEvents()
            self.assertTrue(self.window._closed)
            self.assertFalse(self.window.widget.isVisible())


if __name__ == '__main__':
    unittest.main()
