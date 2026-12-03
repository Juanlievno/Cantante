import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.setdefault('PYGAME_HIDE_SUPPORT_PROMPT', '1')
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from cantante.desktop.project import Project
from cantante.desktop.runtime import Runtime
from cantante.desktop.stage import compose
from cantante.desktop.window import ControlWindow
from cantante.face.renderer import FaceState

ROOT = Path(__file__).resolve().parents[1]
APP = QApplication.instance() or QApplication([])


class Backend:
    def __init__(self):
        from types import SimpleNamespace
        self.sd = SimpleNamespace(query_devices=lambda: [], query_hostapis=lambda: [])

    def list_devices(self):
        return ()


class QtIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        for folder in ('assets', 'characters', 'config'):
            shutil.copytree(ROOT / folder, self.root / folder,
                            ignore=shutil.ignore_patterns('gemini-private.json', 'gemini-private.*.tmp'))
        (self.root / 'app/cantante/desktop').mkdir(parents=True)
        shutil.copy2(ROOT / 'app/cantante/desktop/control.ui', self.root / 'app/cantante/desktop/control.ui')
        shutil.copy2(ROOT / 'app/cantante/desktop/show.ui', self.root / 'app/cantante/desktop/show.ui')
        self.project = Project(self.root)
        self.window = ControlWindow(self.project, runtime=Runtime(self.project, Backend()), enable_midi=False)
        self.window.show()
        APP.processEvents()

    def tearDown(self):
        self.window.close()
        self.window.widget.close()
        APP.processEvents()
        self.temp.cleanup()

    def test_buttons_import_assign_search_delete_and_restart(self):
        ui = self.window.ui
        ui.categoryCombo.setCurrentIndex(ui.categoryCombo.findData('mouths'))
        image = QImage(320, 180, QImage.Format.Format_ARGB32)
        image.fill(QColor(50, 240, 100, 90))
        source = self.root / 'boca de prueba.png'
        image.save(str(source))
        original = source.read_bytes()
        with patch('cantante.desktop.assets_panel.QFileDialog.getOpenFileNames', return_value=([str(source)], '')):
            QTest.mouseClick(ui.importButton, Qt.MouseButton.LeftButton)
        ui.searchEdit.setText('boca de prueba')
        self.assertEqual(ui.assetList.count(), 1)
        asset_id = self.window.assets.selected_id()
        ui.slotCombo.setCurrentIndex(ui.slotCombo.findData('closed'))
        QTest.mouseClick(ui.assignButton, Qt.MouseButton.LeftButton)
        self.assertEqual(Project(self.root).character['mouths']['closed'], asset_id)
        with patch('cantante.desktop.assets_panel.QMessageBox.question', return_value=QMessageBox.StandardButton.No):
            QTest.mouseClick(ui.deleteButton, Qt.MouseButton.LeftButton)
        self.assertIn(asset_id, Project(self.root).records)
        with patch('cantante.desktop.assets_panel.QMessageBox.question', return_value=QMessageBox.StandardButton.Yes):
            QTest.mouseClick(ui.deleteButton, Qt.MouseButton.LeftButton)
        restarted = Project(self.root)
        self.assertNotIn(asset_id, restarted.records)
        self.assertNotIn('closed', restarted.character['mouths'])
        self.assertEqual(source.read_bytes(), original)
        self.assertEqual(ui.assetList.count(), 0)

    def test_transparent_layers_do_not_paint_black_and_speech_respects_fixed_state(self):
        self.project.character.update(base_asset=None, background_asset=None, eyes={}, mouths={})
        eyes = QImage(320, 180, QImage.Format.Format_ARGB32)
        eyes.fill(Qt.GlobalColor.transparent)
        eyes.setPixelColor(4, 4, QColor('red'))
        eyes_path = self.root / 'red.png'; eyes.save(str(eyes_path))
        eye_id = self.project.import_png(eyes_path, 'eyes')['id']
        self.project.assign('eyes', 'center', eye_id)
        mouth = QImage(320, 180, QImage.Format.Format_ARGB32)
        mouth.fill(Qt.GlobalColor.transparent)
        mouth.setPixelColor(7, 7, QColor('green'))
        mouth_path = self.root / 'green.png'; mouth.save(str(mouth_path))
        mouth_id = self.project.import_png(mouth_path, 'mouths')['id']
        self.project.assign('mouths', 'open', mouth_id)
        fixed = {'mouth_asset': eye_id, 'mouth_mode': 'fixed'}
        frame = compose(self.project, FaceState('center', 'open'), fixed, speaking=True)
        self.assertEqual(frame.pixelColor(0, 0).alpha(), 0)
        self.assertEqual(frame.pixelColor(4, 4), QColor('red'))
        self.assertEqual(frame.pixelColor(4, 4), QColor('red'))
        self.assertEqual(frame.pixelColor(7, 7).alpha(), 0)

    def test_stage_space_is_push_to_talk_and_focus_loss_releases(self):
        with patch.object(self.window, 'press_talk') as press, patch.object(self.window.runtime, 'release') as release:
            self.window.stage.show()
            QTest.keyPress(self.window.stage, Qt.Key.Key_Space)
            QTest.keyRelease(self.window.stage, Qt.Key.Key_Space)
            self.assertEqual(press.call_count, 1)
            self.assertEqual(release.call_count, 1)

    def test_long_error_and_empty_search_remain_accessible(self):
        self.window.ui.searchEdit.setText('does not exist')
        self.assertFalse(self.window.ui.deleteButton.isEnabled())
        detail = 'Error de dispositivo. ' * 100
        self.window.log(detail)
        self.assertIn(detail, self.window.ui.logEdit.toPlainText())

    def test_talking_preserves_visual_and_midi_overrides(self):
        combo = self.window.ui.mouthPreviewCombo
        combo.setCurrentIndex(combo.findData('closed'))
        with patch.object(self.window.runtime, 'press'):
            self.window.press_talk()
        self.assertEqual(combo.currentData(), 'closed')
        self.window.set_midi_layer('mouth', 'open')
        with patch.object(self.window.runtime, 'press'):
            self.window.press_talk()
        self.assertEqual(combo.currentData(), 'open')

    def test_show_buttons_import_assign_and_manage_character_without_changing_conversation(self):
        ui = self.window.ui
        self.window.ui.tabs.setCurrentWidget(self.window.show_widget)
        original = self.project.character_path.read_bytes()
        settings = self.project.settings_path.read_bytes()
        ui.showCategoryCombo.setCurrentIndex(ui.showCategoryCombo.findData('backgrounds'))
        image = QImage(320, 180, QImage.Format.Format_ARGB32)
        image.fill(QColor('blue'))
        source = self.root / 'Fondo SHOW prueba.png'
        image.save(str(source))
        with patch('cantante.desktop.show_panel.QFileDialog.getOpenFileNames', return_value=([str(source)], '')):
            QTest.mouseClick(ui.showImportButton, Qt.MouseButton.LeftButton)
        ui.showSearchEdit.setText('Fondo SHOW prueba')
        self.assertEqual(ui.showAssetList.count(), 1)
        selected = self.window.show_panel.selected_id()
        QTest.mouseClick(ui.showAssignButton, Qt.MouseButton.LeftButton)
        self.assertEqual(self.project.show.character['background_asset'], selected)
        with patch('cantante.desktop.show_panel.QInputDialog.getText', return_value=('Segundo SHOW', True)):
            QTest.mouseClick(ui.showNewButton, Qt.MouseButton.LeftButton)
        self.assertEqual(ui.showCharacterCombo.count(), 2)
        with patch('cantante.desktop.show_panel.QInputDialog.getText', return_value=('Azul', True)):
            QTest.mouseClick(ui.showRenameButton, Qt.MouseButton.LeftButton)
        self.assertEqual(Project(self.root).show.character['name'], 'Azul')
        self.assertEqual(self.project.character_path.read_bytes(), original)
        self.assertEqual(self.project.settings_path.read_bytes(), settings)
        self.assertEqual(self.window.runtime.mode, 'face')
        self.assertIsNone(self.window.runtime.level_input)

    def test_live_show_ptt_and_return_select_correct_character_and_preview_is_private(self):
        # Legacy profiles apply only without a global state. The disposable
        # fixture may inherit a state saved by the user between test runs.
        self.window.activate_visual_state(None, persist=False)
        for color, assign in [('red', self.project.assign), ('blue', self.project.show.assign)]:
            image = QImage(320, 180, QImage.Format.Format_ARGB32)
            image.fill(QColor(color))
            path = self.root / f'{color}.png'
            image.save(str(path))
            record = self.project.import_png(path, 'mouths')
            assign('mouths', 'open', record['id'])
        face = FaceState('center', 'open')
        self.window.runtime.mode = 'show'
        self.window.render_frames(face, False)
        self.assertEqual(self.window.stage.frame.pixelColor(0, 0), QColor('blue'))
        self.window.render_frames(face, True)
        self.assertEqual(self.window.stage.frame.pixelColor(0, 0), QColor('red'))
        self.window.render_frames(face, False)
        self.assertEqual(self.window.stage.frame.pixelColor(0, 0), QColor('blue'))
        self.window.runtime.mode = 'face'
        self.window.ui.settingsButton.setChecked(True)
        self.window.ui.tabs.setCurrentWidget(self.window.show_widget)
        self.window.ui.showLegacyButton.setChecked(True)
        self.window.ui.showMouthCombo.setCurrentIndex(self.window.ui.showMouthCombo.findData('open'))
        self.window.render_frames(face, False)
        self.assertEqual(self.window.preview.frame.pixelColor(0, 0), QColor('blue'))
        self.assertEqual(self.window.stage.frame.pixelColor(0, 0), QColor('red'))

    def test_show_activation_uses_existing_mode_route(self):
        self.window.ui.tabs.setCurrentWidget(self.window.show_widget)
        with patch.object(self.window.runtime, 'set_mode') as route:
            QTest.mouseClick(self.window.ui.showActivateButton, Qt.MouseButton.LeftButton)
        route.assert_called_once_with('show')

    def test_gemini_key_save_is_private_and_preserves_legacy_settings(self):
        from cantante.conversation.credentials import load_key
        ui = self.window.ui
        old_model = self.project.settings.get('groq_model', 'openai/gpt-oss-20b')
        ui.providerCombo.setCurrentIndex(ui.providerCombo.findData('gemini'))
        ui.geminiKeyEdit.setText('fake-private-key-123')
        ui.modelEdit.setText('gemini-test-model')
        QTest.mouseClick(ui.saveVoiceButton, Qt.MouseButton.LeftButton)
        restarted = Project(self.root)
        self.assertEqual(restarted.settings['conversation_provider'], 'gemini')
        self.assertEqual(restarted.settings['gemini_model'], 'gemini-test-model')
        self.assertEqual(load_key(self.root), 'fake-private-key-123')
        self.assertEqual(ui.geminiKeyEdit.text(), '')
        self.assertNotIn('fake-private-key-123', restarted.settings_path.read_text(encoding='utf-8'))
        self.window.log('Error simulado fake-private-key-123')
        self.assertNotIn('fake-private-key-123', ui.logEdit.toPlainText())
        self.assertEqual(ui.providerCombo.count(), 1)
        self.assertFalse(ui.providerCombo.isEnabled())
        self.assertEqual(restarted.settings.get('groq_model', 'openai/gpt-oss-20b'), old_model)
        self.assertEqual(load_key(self.root), 'fake-private-key-123')

    def test_save_and_connect_uses_the_native_streaming_session(self):
        ui = self.window.ui
        ui.providerCombo.setCurrentIndex(ui.providerCombo.findData('gemini'))
        ui.geminiKeyEdit.setText('fake-private-key-123')
        with patch.object(self.window.runtime, 'connect_conversation') as connect, patch(
                'cantante.conversation.gemini_live.GeminiLiveClient.check_connection') as check:
            QTest.mouseClick(ui.testGeminiButton, Qt.MouseButton.LeftButton)
            connect.assert_called_once_with()
            check.assert_not_called()
            self.assertIn('Conectando voz', ui.geminiStatus.text())
            self.assertEqual(ui.geminiKeyEdit.text(), '')

    def test_gemini_missing_key_diagnostic_does_not_call_network(self):
        ui = self.window.ui
        ui.providerCombo.setCurrentIndex(ui.providerCombo.findData('gemini'))
        with patch('cantante.conversation.gemini_live.GeminiLiveClient.check_connection') as check:
            QTest.mouseClick(ui.testGeminiButton, Qt.MouseButton.LeftButton)
            check.assert_not_called()
        self.assertIn('Falta la clave Gemini', ui.logEdit.toPlainText())


if __name__ == '__main__':
    unittest.main()
