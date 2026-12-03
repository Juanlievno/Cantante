"""Offline MIDI messages through the real mapping store and Qt adapter."""
import unittest
from unittest.mock import patch
from tests import test_qt_integration as qt
from tools.audit_usability import Midi
from cantante.desktop.midi_panel import MidiPanel
from cantante.midi.mappings import MappingStore, MidiMapping
from cantante.midi.messages import MidiMessage


def msg(kind='program', number=0, value=0, channel=5):
    return MidiMessage('fixture', kind, channel, number, value)


class MidiBehaviorTests(unittest.TestCase):
    tearDown = qt.QtIntegrationTests.tearDown

    def setUp(self):
        qt.QtIntegrationTests.setUp(self)
        self.window.timer.stop()
        self.window.runtime.mode = 'conversation'
        with patch('cantante.desktop.midi_panel.MidiService', return_value=Midi()):
            self.panel = self.window.midi = MidiPanel(self.window)
        self.panel.store = MappingStore()
        self.panel.service.is_open = True

    def select(self, action, behavior):
        ui = self.window.ui
        ui.midiActionCombo.setCurrentIndex(ui.midiActionCombo.findData(action))
        index = ui.midiBehaviorCombo.findData(behavior)
        self.assertGreaterEqual(index, 0, 'Missing behavior: ' + behavior)
        ui.midiBehaviorCombo.setCurrentIndex(index)

    def receive(self, *messages):
        with patch.object(self.panel.service, 'poll', return_value=list(messages)):
            self.panel.poll()

    def learn(self, *messages):
        self.window.ui.learnMidiButton.setChecked(True)
        self.panel.learn()
        self.receive(*messages)

    def test_historical_behaviors_survive_load(self):
        MappingStore([MidiMapping('eyes_closed', 'fixed', msg())]).save(self.panel.path)
        self.panel.reload_store()
        self.assertEqual(self.panel.store.mapping_for('eyes_closed').behavior, 'fixed')

    def test_pc_zero_fixed_learns_repeats_and_never_writes_profile(self):
        before = self.project.character_path.read_bytes()
        self.select('eyes_closed', 'fixed')
        self.learn(msg())
        self.assertFalse(self.window.ui.learnMidiButton.isChecked())
        self.receive(msg())
        self.assertEqual(self.window.ui.eyePreviewCombo.currentData(), 'closed')
        self.panel.dispatch('eyes_left', True, source='keyboard')
        self.receive(msg())
        self.assertEqual(self.window.ui.eyePreviewCombo.currentData(), 'closed')
        self.window.release_all()
        self.receive(msg())
        self.assertEqual(self.window.ui.eyePreviewCombo.currentData(), 'closed')
        self.assertEqual(self.project.character_path.read_bytes(), before)

    def test_pc_toggle_releases_and_rearms_after_release_all(self):
        self.select('eyes_closed', 'toggle')
        self.learn(msg())
        self.receive(msg())
        self.assertEqual(self.window.ui.eyePreviewCombo.currentData(), 'closed')
        self.receive(msg())
        self.assertIsNone(self.window.ui.eyePreviewCombo.currentData())
        self.receive(msg())
        self.window.release_all()
        self.receive(msg())
        self.assertEqual(self.window.ui.eyePreviewCombo.currentData(), 'closed')

    def test_pair_pc_press_release_restores_state_and_persists_pair(self):
        self.project.character['states'].update(base={'label': 'Base'}, alt={'label': 'Alt'})
        self.window.activate_visual_state('base')
        before = self.project.character_path.read_bytes()
        self.panel.refresh_actions()
        self.select('state:alt', 'paired')
        self.learn(msg(), msg(number=1, value=1))
        self.assertFalse(self.window.ui.learnMidiButton.isChecked())
        self.panel.reload_store()
        self.receive(msg())
        self.assertEqual(self.window.active_state, 'alt')
        self.receive(msg(number=1, value=1, channel=6))
        self.assertEqual(self.window.active_state, 'alt')
        self.receive(msg(number=1, value=1))
        self.assertEqual(self.window.active_state, 'base')
        self.assertEqual(self.project.character_path.read_bytes(), before)

    def test_pc_momentary_requests_release_message_instead_of_rejecting(self):
        self.select('eyes_closed', 'momentary')
        self.learn(msg())
        self.assertTrue(self.window.ui.learnMidiButton.isChecked())
        self.receive(msg(number=1, value=1))
        self.assertFalse(self.window.ui.learnMidiButton.isChecked())
        self.receive(msg(), msg(number=1, value=1))
        self.assertIsNone(self.window.ui.eyePreviewCombo.currentData())
        self.assertIsNotNone(self.panel.store.mapping_for('eyes_closed'))

    def test_cc_two_nonzero_values_activate_and_release(self):
        self.select('eyes_closed', 'paired')
        self.learn(msg('cc', 20, 127), msg('cc', 20, 64))
        self.receive(msg('cc', 20, 127))
        self.assertEqual(self.window.ui.eyePreviewCombo.currentData(), 'closed')
        self.receive(msg('cc', 20, 2))
        self.assertEqual(self.window.ui.eyePreviewCombo.currentData(), 'closed')
        self.receive(msg('cc', 20, 64))
        self.assertIsNone(self.window.ui.eyePreviewCombo.currentData())

    def test_short_long_can_use_same_cc_different_values_including_zero(self):
        self.select('eyes_closed', 'fixed')
        self.learn(msg('cc', 20, 0))
        self.select('eyes_left', 'fixed')
        with patch('cantante.desktop.midi_panel.QMessageBox.question', side_effect=AssertionError('Distinct CC values')):
            self.learn(msg('cc', 20, 127))
        self.receive(msg('cc', 20, 0))
        self.assertEqual(self.window.ui.eyePreviewCombo.currentData(), 'closed')
        self.receive(msg('cc', 20, 127))
        self.assertEqual(self.window.ui.eyePreviewCombo.currentData(), 'left')

    def test_note_on_off_still_holds_and_toggle_ignores_note_off(self):
        self.select('eyes_closed', 'momentary')
        self.learn(msg('note', 60, 99))
        self.receive(msg('note', 60, 20))
        self.assertEqual(self.window.ui.eyePreviewCombo.currentData(), 'closed')
        self.receive(msg('note', 60, 0))
        self.assertIsNone(self.window.ui.eyePreviewCombo.currentData())
        self.select('eyes_closed', 'toggle')
        self.learn(msg('note', 60, 99))
        self.receive(msg('note', 60, 20), msg('note', 60, 0))
        self.assertEqual(self.window.ui.eyePreviewCombo.currentData(), 'closed')
        self.receive(msg('note', 60, 60))
        self.assertIsNone(self.window.ui.eyePreviewCombo.currentData())

    def test_pair_cancel_does_not_replace_saved_mapping(self):
        original = MidiMapping('eyes_closed', 'fixed', msg(number=7))
        self.panel.store.assign(original)
        self.select('eyes_closed', 'paired')
        self.learn(msg())
        self.window.ui.learnMidiButton.setChecked(False)
        self.panel.learn()
        self.assertEqual(self.panel.store.mapping_for('eyes_closed'), original)
        self.assertNotIn('esperando', self.window.ui.midiMappingLabel.text())

    def test_pair_pc_drives_ptt_without_a_screen_button(self):
        self.select('conversation_push_to_talk', 'paired')
        self.learn(msg(), msg(number=1, value=1))
        with patch.object(self.window.runtime, 'press') as press, patch.object(self.window.runtime, 'release') as release:
            self.receive(msg(), msg(number=1, value=1))
        press.assert_called_once()
        release.assert_called_once()

    def test_oneshot_repeats_after_note_off_and_accepts_separate_note_off_action(self):
        self.select('eyes_closed', 'one-shot')
        self.learn(msg('note', 60, 100))
        self.receive(msg('note', 60, 50))
        self.panel.dispatch('eyes_left', True)
        self.receive(msg('note', 60, 70))
        self.assertEqual(self.window.ui.eyePreviewCombo.currentData(), 'left')
        self.receive(msg('note', 60, 0), msg('note', 60, 75))
        self.assertEqual(self.window.ui.eyePreviewCombo.currentData(), 'closed')
        self.select('eyes_left', 'fixed')
        self.learn(msg('note', 60, 0))
        self.receive(msg('note', 60, 0))
        self.assertEqual(self.window.ui.eyePreviewCombo.currentData(), 'left')

    def test_learning_other_action_does_not_desynchronize_active_toggle(self):
        self.select('eyes_closed', 'toggle')
        self.learn(msg())
        self.receive(msg())
        self.select('mouth_closed', 'fixed')
        self.learn(msg(number=2))
        self.receive(msg())
        self.assertIsNone(self.window.ui.eyePreviewCombo.currentData())

    def test_idle_does_not_arm_toggle_before_performance(self):
        self.select('eyes_closed', 'toggle')
        self.learn(msg())
        self.window.runtime.mode = 'face'
        self.receive(msg())
        self.window.runtime.mode = 'conversation'
        self.receive(msg())
        self.assertEqual(self.window.ui.eyePreviewCombo.currentData(), 'closed')


class MappingPairTests(unittest.TestCase):
    def test_pair_retarget_preserves_both_messages_and_value_rule(self):
        store = MappingStore([MidiMapping('eyes_closed', 'paired', msg('cc', 20, 127),
                                         msg('cc', 20, 64), True)])
        store.retarget_port('fixture', 'chosen')
        entry = store.mapping_for('eyes_closed')
        self.assertEqual(entry.release_message.port, 'chosen')
        self.assertEqual(entry.message.port, 'chosen')
        self.assertTrue(entry.match_value)
        self.assertEqual(store.dispatch(entry.message), (('eyes_closed', True),))
        self.assertEqual(store.dispatch(entry.release_message), (('eyes_closed', False),))

    def test_release_message_cannot_silently_conflict_with_another_action(self):
        store = MappingStore([MidiMapping('eyes_closed', 'paired', msg(), msg(number=1), True)])
        self.assertFalse(store.assign(MidiMapping('eyes_left', 'fixed', msg(number=1))))
        self.assertEqual(len(store.mappings), 1)


if __name__ == '__main__':
    unittest.main()
