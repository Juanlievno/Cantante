"""Global appearance contracts: real Qt composition and disposable project data."""
from copy import deepcopy
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
from PySide6.QtGui import QColor, QImage
from cantante.desktop.project import Project
from cantante.desktop.stage import compose
from cantante.face.renderer import FaceState
from tests import test_qt_integration as fixtures


class GlobalStateTests(unittest.TestCase):
    def setUp(self):
        fixtures.QtIntegrationTests.setUp(self)
        self.window.runtime.mode='conversation'
    tearDown = fixtures.QtIntegrationTests.tearDown

    def asset(self, name, color, category):
        image = QImage(*self.project.canvas, QImage.Format.Format_ARGB32)
        image.fill(QColor(color))
        path = self.root / (name + '.png'); image.save(str(path))
        return self.project.import_png(path, category)['id']

    def test_fixed_state_is_respected_while_speaking(self):
        red = self.asset('fixed', 'red', 'mouths')
        blue = self.asset('automatic', 'blue', 'mouths')
        character = {'eyes': {}, 'mouths': {'open': blue}}
        frame = compose(self.project, FaceState('center', 'open'),
                        {'mouth_asset': red, 'mouth_mode': 'fixed'}, speaking=True, character=character)
        self.assertEqual(frame.pixelColor(0, 0), QColor('red'))

    def test_global_state_applies_to_show_and_busy_conversation(self):
        red = self.asset('state', 'red', 'mouths')
        self.project.character['states']['Global'] = {'mouth_asset': red, 'mouth_mode': 'fixed'}
        self.window.active_state = 'Global'
        self.window.release_layers()
        for mode, busy in [('show', False), ('conversation', True), ('conversation', False)]:
            self.window.runtime.mode = mode
            self.window.render_frames(FaceState('center', 'closed'), busy)
            self.assertEqual(self.window.stage.frame.pixelColor(0, 0), QColor('red'), (mode, busy))

    def test_more_than_three_named_mouths_persist(self):
        for name, color in zip(('A', 'E', 'I', 'O', 'U'), ('red', 'blue', 'green', 'yellow', 'white')):
            self.project.assign('mouths', name, self.asset(name, color, 'mouths'))
        reopened = Project(self.root)
        self.assertTrue(all(v in reopened.character['mouths'] for v in 'AEIOU'))

    def test_activation_keeps_conversation_identity_and_does_not_interrupt(self):
        conversation = SimpleNamespace(interrupt=Mock(), close=Mock(), _history=['retained'])
        self.window.runtime.conversation = conversation
        self.project.character['states']['Global'] = {'mouth_mode': 'audio'}
        self.window.assets.refresh_states()
        ui = self.window.ui
        ui.stateCombo.setCurrentIndex(ui.stateCombo.findData('Global'))
        self.window.assets.activate_state()
        self.assertIs(self.window.runtime.conversation, conversation)
        conversation.interrupt.assert_not_called()
        conversation.close.assert_not_called()
        self.assertEqual(conversation._history, ['retained'])
        self.assertEqual(Project(self.root).character.get('default_state'), 'Global')
        self.window.runtime.conversation = None

    def test_five_volume_ranges_select_images_at_exact_boundaries(self):
        colors = ('red', 'blue', 'green', 'yellow', 'white')
        rows = [{'min': threshold, 'asset': self.asset(str(i), color, 'mouths')}
                for i, (threshold, color) in enumerate(zip((0., .1, .25, .5, .8), colors))]
        state = {'mouth_mode': 'audio', 'mouth_levels': rows, 'eyes': {}, 'base_asset': None, 'background_asset': None}
        for level, color in ((0, 'red'), (.099, 'red'), (.1, 'blue'), (.249, 'blue'),
                             (.25, 'green'), (.5, 'yellow'), (.8, 'white'), (1.2, 'white')):
            frame = compose(self.project, FaceState('center', 'closed'), state,
                            speaking=True, audio_level=level)
            self.assertEqual(frame.pixelColor(0, 0), QColor(color))

    def test_fixed_eyes_without_blink_survive_closed_animation_frame(self):
        red = self.asset('eyes-fixed', 'red', 'eyes')
        blue = self.asset('eyes-blink', 'blue', 'eyes')
        state = {'eyes_mode': 'fixed', 'eyes_asset': red, 'blink': False,
                 'eyes': {'closed': blue}, 'mouths': {}, 'base_asset': None, 'background_asset': None}
        for speaking in (True, False):
            frame = compose(self.project, FaceState('closed', 'closed'), state, speaking=speaking)
            self.assertEqual(frame.pixelColor(0, 0), QColor('red'))

    def test_deleted_image_is_detached_from_saved_animation_ranges(self):
        asset = self.asset('range', 'red', 'mouths')
        self.project.character['states']['Ranges'] = {
            'mouth_mode': 'audio', 'mouth_levels': [{'min': 0, 'asset': asset}], 'mouths': {'A': asset}}
        self.project.save_character()
        self.assertTrue(self.project.references(asset))
        self.project.delete_asset(asset, detach=True)
        state = Project(self.root).character['states']['Ranges']
        self.assertEqual(state['mouth_levels'], [])
        self.assertEqual(state['mouths'], {})

    def test_midi_menu_contains_custom_mouth_assets_and_global_states(self):
        from cantante.desktop.midi_panel import MidiPanel
        from unittest.mock import patch
        from tools.audit_usability import Midi
        asset = self.asset('Quinta boca', 'red', 'mouths')
        self.project.character['states']['Global'] = {'mouth_mode': 'audio'}
        with patch('cantante.desktop.midi_panel.MidiService', return_value=Midi()):
            self.window.midi = MidiPanel(self.window)
        combo = self.window.ui.midiActionCombo
        actions = [combo.itemData(i) for i in range(combo.count())]
        self.assertIn('state:Global', actions)
        self.assertIn('mouth_asset:' + asset, actions)

    def test_editor_saves_five_custom_ranges_and_cancel_does_not_modify_project(self):
        from cantante.desktop.state_editor import StateEditor
        assets = [self.asset(f'range-{i}', color, 'mouths') for i, color in
                  enumerate(('red', 'blue', 'green', 'yellow', 'white'))]
        before = deepcopy(self.project.character)
        editor = StateEditor(self.project)
        editor.name_edit.setText('Cinco bocas')
        editor.table.setRowCount(0)
        for minimum, asset in zip((0, .1, .25, .5, .8), assets):
            editor.add_range(minimum, asset)
        editor.volume.setValue(51)
        self.assertEqual(editor.preview.frame.pixelColor(0, 0), QColor('yellow'))
        editor.accept()
        self.assertEqual([row['min'] for row in editor.value['mouth_levels']], [0, .1, .25, .5, .8])
        self.assertEqual([row['asset'] for row in editor.value['mouth_levels']], assets)
        self.assertEqual(self.project.character, before)
        editor.close()
        editor = StateEditor(self.project, editor.value, name='Cinco bocas')
        editor.table.cellWidget(1, 0).setValue(0)
        with self.assertRaisesRegex(ValueError, 'mismo volumen'):
            editor.read_value()
        editor.reject()
        self.assertEqual(self.project.character, before)

    def test_midi_channel_and_overlapping_notes_return_to_global_state(self):
        from cantante.desktop.midi_panel import MidiPanel
        from cantante.midi.messages import MidiMessage
        from cantante.midi.mappings import MidiMapping
        from unittest.mock import patch
        from tools.audit_usability import Midi
        red = self.asset('MIDI-1', 'red', 'mouths')
        blue = self.asset('MIDI-2', 'blue', 'mouths')
        self.window.assets.refresh()
        with patch('cantante.desktop.midi_panel.MidiService', return_value=Midi()):
            self.window.midi = panel = MidiPanel(self.window)
        for asset, channel in ((red, 0), (blue, 1)):
            panel.store.assign(MidiMapping('mouth_asset:' + asset, 'momentary', MidiMessage('test', 'note', channel, 60, 100)))
        def send(channel, value):
            panel.service.poll = lambda: [MidiMessage('test', 'note', channel, 60, value)]
            panel.poll()
        send(0, 100)
        self.assertEqual(self.window.ui.mouthPreviewCombo.currentData(), 'asset:' + red)
        send(1, 100)
        send(0, 0)
        self.assertEqual(self.window.ui.mouthPreviewCombo.currentData(), 'asset:' + blue)
        self.window.render_frames(FaceState('center', 'closed'), True)
        self.assertEqual(self.window.stage.frame.pixelColor(0, 0), QColor('blue'))
        send(1, 0)
        self.assertIsNone(self.window.ui.mouthPreviewCombo.currentData())

    def test_conversation_level_drives_range_without_interrupt(self):
        from cantante.face.animator import RuntimeState
        red = self.asset('low', 'red', 'mouths')
        blue = self.asset('high', 'blue', 'mouths')
        self.project.character['states']['Level'] = {'mouth_mode': 'audio', 'mouth_levels':
            [{'min': 0, 'asset': red}, {'min': .8, 'asset': blue}]}
        self.window.active_state = 'Level'
        snapshot = SimpleNamespace(state=RuntimeState.SPEAKING, audio_level=.9,
            face=FaceState('center', 'open'), status='HABLANDO', error=None)
        conversation = SimpleNamespace(tick=lambda _: snapshot, close=Mock(), interrupt=Mock())
        self.window.runtime.conversation = conversation
        face, _, _, _, busy = self.window.runtime.tick()
        self.window.render_frames(face, busy)
        self.assertEqual(self.window.stage.frame.pixelColor(0, 0), QColor('blue'))
        conversation.interrupt.assert_not_called()
        self.window.runtime.conversation = None

    def test_new_state_button_saves_ranges_and_live_selector_activates_without_stopping(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QDialog
        from cantante.desktop.state_editor import StateEditor
        from unittest.mock import patch
        blue = self.asset('Boca prueba', 'blue', 'mouths')
        self.window.active_state = None
        def fill(editor):
            editor.name_edit.setText('Rangos guardados')
            editor.table.setRowCount(0)
            editor.add_range(0, blue)
            editor.blink.setChecked(False)
            editor.accept()
            return QDialog.DialogCode.Accepted
        with patch.object(StateEditor, 'exec', new=fill):
            QTest.mouseClick(self.window.ui.saveStateButton, Qt.MouseButton.LeftButton)
        reopened = Project(self.root)
        self.assertIn('Rangos guardados', reopened.character['states'], self.window.ui.logEdit.toPlainText())
        saved = reopened.character['states']['Rangos guardados']
        self.assertEqual(saved['mouth_levels'], [{'min': 0, 'asset': blue}])
        self.assertFalse(saved['blink'])
        conversation = SimpleNamespace(interrupt=Mock(), close=Mock())
        self.window.runtime.conversation = conversation
        combo = self.window.ui.liveStateCombo
        combo.setCurrentIndex(combo.findData('Rangos guardados'))
        conversation.interrupt.assert_not_called()
        self.assertEqual(self.window.active_state, 'Rangos guardados')
        self.assertEqual(Project(self.root).character['default_state'], 'Rangos guardados')
        self.window.runtime.conversation = None

    def test_momentary_midi_state_restores_previous_without_saving_temporary_choice(self):
        from cantante.desktop.midi_panel import MidiPanel
        from cantante.midi.messages import MidiMessage
        from cantante.midi.mappings import MidiMapping
        from unittest.mock import patch
        from tools.audit_usability import Midi
        self.project.character['states'].update(One={'mouth_mode': 'audio'}, Two={'mouth_mode': 'audio'})
        self.window.activate_visual_state('One')
        with patch('cantante.desktop.midi_panel.MidiService', return_value=Midi()):
            self.window.midi = panel = MidiPanel(self.window)
        panel.store.assign(MidiMapping('state:Two', 'momentary', MidiMessage('test', 'note', 0, 60, 100)))
        panel.dispatch('state:Two', True)
        self.assertEqual(self.window.active_state, 'Two')
        self.assertEqual(Project(self.root).character['default_state'], 'One')
        panel.dispatch('state:Two', False)
        self.assertEqual(self.window.active_state, 'One')
