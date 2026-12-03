"""Presentation checks on disposable profiles, without hardware or a provider."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from PySide6.QtCore import Qt, QEvent
from PySide6.QtTest import QTest
from tests import test_qt_integration as qt


class PresentationTests(unittest.TestCase):
    def tearDown(self):
        # SimpleNamespace represents a UI snapshot, not an engine to close.
        self.window.runtime.conversation = None
        qt.QtIntegrationTests.tearDown(self)
        self.window.stage.deleteLater()
        self.window.widget.deleteLater()
        self.window.deleteLater()
        qt.APP.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def setUp(self):
        qt.QtIntegrationTests.setUp(self)
        self.window.timer.stop()

    def test_reason_for_disabled_talk_tracks_actual_input_readiness(self):
        w = self.window
        w.runtime.mode = 'conversation'
        w.runtime.conversation = SimpleNamespace(ready=True, input_ready=False,
                                                _busy=False, latency=None)
        w.daily.poll()
        self.assertFalse(w.ui.talkButton.isEnabled())
        self.assertIn('micrófono', w.ui.voiceHint.text().lower())
        w.runtime.conversation.input_ready = True
        w.daily.poll()
        self.assertTrue(w.ui.talkButton.isEnabled())
        self.assertIn('Suelta', w.ui.voiceHint.text())
        w.runtime.conversation = None

    def test_show_distinguishes_connected_session_from_listening(self):
        w = self.window
        w.runtime.mode = 'show'
        w.runtime.conversation = SimpleNamespace(ready=True, input_ready=False,
                                                _busy=False, latency=None)
        w.daily.poll()
        self.assertIn('SHOW', w.ui.voiceHint.text())
        self.assertIn('conectada', w.ui.voiceHint.text())
        self.assertFalse(w.ui.talkButton.isEnabled())
        self.assertTrue(w.ui.connectVoiceButton.isEnabled())
        w.runtime.conversation = None

    def test_editing_tabs_does_not_change_mode_or_disconnect(self):
        w = self.window
        with patch.object(w.runtime, 'reset_conversation') as reset:
            for index in range(w.ui.tabs.count()):
                w.ui.tabs.setCurrentIndex(index)
            self.assertEqual(w.runtime.mode, 'face')
            reset.assert_not_called()
        self.assertEqual(w.ui.tabs.tabText(3), 'Voz e IA')

    def test_operation_buttons_use_existing_mode_selection(self):
        w = self.window
        with patch.object(w.runtime, 'set_mode') as change:
            QTest.mouseClick(w.presentation.mode_buttons['conversation'], Qt.MouseButton.LeftButton)
            self.assertEqual(w.ui.modeCombo.currentData(), 'conversation')
            QTest.mouseClick(w.presentation.mode_buttons['conversation'], Qt.MouseButton.LeftButton)
            self.assertTrue(w.presentation.mode_buttons['conversation'].isChecked())
            change.assert_called_once_with('conversation')

    def test_library_actions_fit_without_scrolling_at_1280_800(self):
        w = self.window
        w.widget.resize(1280, 800)
        qt.APP.processEvents()
        scroll = w.presentation.editor_scrolls[0]
        for button in (w.ui.importButton, w.ui.assignButton, w.ui.editStateButton):
            for corner in (button.rect().topLeft(), button.rect().bottomRight()):
                pos = button.mapTo(scroll.viewport(), corner)
                self.assertTrue(scroll.viewport().rect().contains(pos), button.objectName())

    def test_operation_keeps_talk_and_reason_visible_at_1024_768(self):
        w = self.window
        w.ui.modeCombo.setCurrentIndex(w.ui.modeCombo.findData('conversation'))
        w.daily.settings_button.setChecked(False)
        w.widget.resize(1024, 768)
        w.daily.poll()
        qt.APP.processEvents()
        view = w.presentation.operation_scroll.viewport()
        for widget in (w.ui.talkButton, w.ui.voiceHint, w.ui.liveStateCombo):
            for corner in (widget.rect().topLeft(), widget.rect().bottomRight()):
                self.assertTrue(view.rect().contains(widget.mapTo(view, corner)), widget.objectName())

    def test_asset_browser_can_reach_all_items_and_edit_does_not_save(self):
        w = self.window
        before = self.project.character_path.read_bytes()
        w.ui.categoryCombo.setCurrentIndex(w.ui.categoryCombo.findData('mouths'))
        self.assertGreater(w.ui.assetList.count(), 3)
        w.ui.assetList.setCurrentRow(w.ui.assetList.count() - 1)
        w.ui.assetList.scrollToItem(w.ui.assetList.currentItem())
        self.assertIsNotNone(w.assets.selected_id())
        self.assertEqual(before, self.project.character_path.read_bytes())

    def test_keyboard_and_ptt_are_not_rebound_by_presentation(self):
        w = self.window
        w.runtime.mode = 'conversation'
        w.runtime.conversation = SimpleNamespace(ready=True, input_ready=True,
                                                _busy=False, latency=None)
        w.daily.poll()
        with patch.object(w, 'press_talk') as press, patch.object(w.runtime, 'release') as release:
            QTest.mousePress(w.ui.talkButton, Qt.MouseButton.LeftButton)
            QTest.mouseRelease(w.ui.talkButton, Qt.MouseButton.LeftButton)
            press.assert_called_once()
            release.assert_called_once()
        w.runtime.conversation = None
