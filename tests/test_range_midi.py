"""A range can listen to amplitude and an optional channel-specific MIDI note."""
from copy import deepcopy
from unittest.mock import patch
from PySide6.QtGui import QColor
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QPushButton
from cantante.desktop.state_editor import StateEditor
from cantante.desktop.midi_panel import MidiPanel
from cantante.desktop.project import Project
from cantante.face.renderer import FaceState
from cantante.midi.messages import MidiMessage
from tests import test_global_states as fixtures
from tools.audit_usability import Midi
import unittest


class RangeMidiTests(unittest.TestCase):
    setUp = fixtures.GlobalStateTests.setUp
    tearDown = fixtures.GlobalStateTests.tearDown
    asset = fixtures.GlobalStateTests.asset

    def test_library_dialog_learns_on_shared_input_and_saves_state(self):
        asset = self.asset('learn', 'red', 'mouths')
        with patch('cantante.desktop.midi_panel.MidiService', return_value=Midi()):
            self.window.midi = panel = MidiPanel(self.window)
        panel.service.select_port('test')
        self.project.character['states']['Learn'] = {'mouth_levels': [{'min': 0, 'asset': asset}]}
        def operate_dialog():
            editor = self.window.widget.findChild(StateEditor)
            editor.learn_button.click()
            messages = [MidiMessage('test', 'note', 2, 64, 100)]
            panel.service.poll = lambda: [messages.pop()] if messages else []
            panel.poll()
            editor.accept()
        QTimer.singleShot(0, operate_dialog)
        self.window.assets._edit_state('Learn')
        saved = Project(self.root).character['states']['Learn']['mouth_levels'][0]
        self.assertEqual(saved, {'min': 0, 'asset': asset, 'midi_note': 64, 'midi_channel': 2})

    def test_learn_captures_note_and_channel_without_running_global_actions(self):
        asset = self.asset('learn', 'red', 'mouths')
        before = deepcopy(self.project.character)
        with patch('cantante.desktop.midi_panel.MidiService', return_value=Midi()):
            self.window.midi = panel = MidiPanel(self.window)
        panel.service.select_port('test')
        editor = StateEditor(self.project, {'mouth_levels': [{'min': 0, 'asset': asset}]},
                             name='Learn', parent=self.window.widget, midi=panel)
        button = editor.findChild(QPushButton, 'learnRangeMidiButton')
        self.assertIsNotNone(button, 'The range editor needs a MIDI Learn control')
        button.click()
        panel.service.poll = lambda: [MidiMessage('test', 'cc', 0, 7, 100),
                                     MidiMessage('test', 'note', 0, 60, 0)]
        panel.poll()
        self.assertNotIn('midi_note', editor.read_value()['mouth_levels'][0])
        panel.service.poll = lambda: [MidiMessage('test', 'note', 15, 0, 100),
                                     MidiMessage('test', 'note', 15, 0, 0)]
        with patch.object(panel.store, 'dispatch') as dispatch:
            panel.poll()
            dispatch.assert_not_called()
        self.assertEqual(editor.read_value()['mouth_levels'][0],
                         {'min': 0, 'asset': asset, 'midi_note': 0, 'midi_channel': 15})
        self.assertFalse(button.isChecked())
        editor.reject()
        self.assertEqual(self.project.character, before)

    def test_cancel_and_close_release_learning_without_changing_saved_maps(self):
        asset = self.asset('learn', 'red', 'mouths')
        with patch('cantante.desktop.midi_panel.MidiService', return_value=Midi()):
            self.window.midi = panel = MidiPanel(self.window)
        panel.service.select_port('test')
        before = panel.path.read_bytes() if panel.path.exists() else None
        editor = StateEditor(self.project, {'mouth_levels': [{'min': 0, 'asset': asset}]},
                             name='Learn', parent=self.window.widget, midi=panel)
        button = editor.findChild(QPushButton, 'learnRangeMidiButton')
        self.assertIsNotNone(button, 'The range editor needs cancellable MIDI Learn')
        button.click(); button.click()
        panel.service.poll = lambda: [MidiMessage('test', 'note', 0, 60, 100)]
        panel.poll()
        self.assertNotIn('midi_note', editor.read_value()['mouth_levels'][0])
        button.click(); editor.reject()
        with patch.object(panel.store, 'dispatch', return_value=[]) as dispatch:
            panel.poll()
            dispatch.assert_called_once()
        self.assertEqual(panel.path.read_bytes() if panel.path.exists() else None, before)

    def test_learn_without_open_input_explains_how_to_enable_it(self):
        asset = self.asset('learn', 'red', 'mouths')
        editor = StateEditor(self.project, {'mouth_levels': [{'min': 0, 'asset': asset}]},
                             name='Learn', parent=self.window.widget)
        button = editor.findChild(QPushButton, 'learnRangeMidiButton')
        self.assertIsNotNone(button, 'Missing MIDI Learn button')
        button.click()
        self.assertFalse(button.isChecked())
        self.assertIn('Audio / MIDI', editor.learn_status.text())
        self.assertNotIn('midi_note', editor.read_value()['mouth_levels'][0])
        editor.reject()

    def test_editor_roundtrips_optional_note_zero_and_channel_sixteen(self):
        asset = self.asset('mouth', 'red', 'mouths')
        state = {'mouth_mode': 'audio', 'mouth_levels': [
            {'min': 0, 'asset': asset, 'midi_note': 0, 'midi_channel': 15},
            {'min': .5, 'asset': asset}]}
        before = deepcopy(self.project.character)
        editor = StateEditor(self.project, state, name='Mixed')
        result = editor.read_value()
        self.assertEqual(result['mouth_levels'], state['mouth_levels'])
        editor.reject()
        self.assertEqual(self.project.character, before)
        self.project.character['states']['Mixed'] = result
        self.project.save_character()
        self.assertEqual(Project(self.root).character['states']['Mixed']['mouth_levels'], state['mouth_levels'])
        editor = StateEditor(self.project, result, name='Mixed')
        editor.table.cellWidget(0, 3).setValue(-1)
        self.assertNotIn('midi_note', editor.read_value()['mouth_levels'][0])
        self.assertNotIn('midi_channel', editor.read_value()['mouth_levels'][0])
        self.assertFalse(editor.table.cellWidget(0, 4).isEnabled())
        editor.reject()

    def test_duplicate_note_on_same_channel_is_rejected_but_other_channel_allowed(self):
        asset = self.asset('mouth', 'red', 'mouths')
        state = {'mouth_mode': 'audio', 'mouth_levels': [
            {'min': 0, 'asset': asset, 'midi_note': 60, 'midi_channel': 0},
            {'min': .5, 'asset': asset, 'midi_note': 60, 'midi_channel': 0}]}
        editor = StateEditor(self.project, state, name='Mixed')
        with self.assertRaisesRegex(ValueError, 'nota.*canal'):
            editor.read_value()
        editor.reject()
        state['mouth_levels'][1]['midi_channel'] = 1
        editor = StateEditor(self.project, state, name='Mixed')
        self.assertEqual(len(editor.read_value()['mouth_levels']), 2)
        editor.reject()

    def test_note_temporarily_wins_over_volume_and_release_uses_current_volume(self):
        red = self.asset('low', 'red', 'mouths')
        blue = self.asset('high', 'blue', 'mouths')
        self.project.character['states']['Mixed'] = {'mouth_mode': 'audio', 'mouth_levels': [
            {'min': 0, 'asset': red, 'midi_note': 60, 'midi_channel': 1},
            {'min': .5, 'asset': blue, 'midi_note': 61, 'midi_channel': 1}]}
        self.window.activate_visual_state('Mixed')
        with patch('cantante.desktop.midi_panel.MidiService', return_value=Midi()):
            self.window.midi = panel = MidiPanel(self.window)
        def send(note, value, channel=1):
            panel.service.poll = lambda: [MidiMessage('test', 'note', channel, note, value)]
            panel.poll()
        def pixel(level):
            self.window.runtime.visual_level = level
            self.window.render_frames(FaceState('center', 'closed'), False)
            return self.window.stage.frame.pixelColor(0, 0)
        self.assertEqual(pixel(.8), QColor('blue'))
        # A matching range note must not trigger another global action.
        with patch.object(panel.store, 'dispatch') as global_dispatch:
            send(60, 100)
            global_dispatch.assert_not_called()
        self.assertEqual(pixel(.8), QColor('red'))
        # Changing state clears a held note, even before its Note Off arrives.
        self.project.character['states']['Other'] = {'mouth_mode': 'audio', 'mouth_levels': [
            {'min': 0, 'asset': blue}]}
        self.window.activate_visual_state('Other')
        self.assertEqual(pixel(.1), QColor('blue'))
        send(60, 0)
        self.assertEqual(pixel(.1), QColor('blue'))
        self.window.activate_visual_state('Mixed')
        send(60, 100, channel=0)
        self.assertEqual(pixel(.8), QColor('blue'))
        send(60, 100)
        self.assertEqual(pixel(.8), QColor('red'))
        send(61, 100)
        send(60, 0)
        self.assertEqual(pixel(.1), QColor('blue'))
        send(61, 0)
        self.assertEqual(pixel(.1), QColor('red'))
        self.assertEqual(pixel(.8), QColor('blue'))
