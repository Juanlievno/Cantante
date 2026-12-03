import unittest
from unittest.mock import patch
from types import SimpleNamespace
from tests import test_qt_integration as qt
from tools.audit_usability import Midi
from cantante.desktop.midi_panel import MidiPanel

class ControlsTests(unittest.TestCase):
    tearDown=qt.QtIntegrationTests.tearDown
    def setUp(self):
        qt.QtIntegrationTests.setUp(self)
        self.window.timer.stop()
        self.window.runtime.mode='conversation'
        with patch('cantante.desktop.midi_panel.MidiService',return_value=Midi()):
            self.panel=self.window.midi=MidiPanel(self.window)

    def test_midi_ptt_calls_voice_without_a_screen_button(self):
        with patch.object(self.window,'press_talk',side_effect=AssertionError('No UI button')):
            with patch.object(self.window.runtime,'press') as press, patch.object(self.window.runtime,'release') as release:
                self.panel.dispatch('conversation_push_to_talk',True)
                self.panel.dispatch('conversation_push_to_talk',False)
        press.assert_called_once()
        release.assert_called_once()

    def test_recipient_selector_is_fixed_while_connected(self):
        self.window.runtime.conversation=SimpleNamespace(ready=True,_busy=False,input_ready=True,latency=None)
        self.window.daily.poll()
        self.assertFalse(self.window.lab.audience.isEnabled())
        self.window.runtime.conversation=None
        self.window.daily.poll()
        self.assertTrue(self.window.lab.audience.isEnabled())

    def test_two_sources_keep_state_until_both_release(self):
        self.project.character['states'].update(base={'label':'Base'},temporary={'label':'Temporal'})
        self.window.activate_visual_state('base')
        before=self.project.character_path.read_bytes()
        self.panel.dispatch('state:temporary',True,source='key:A')
        self.panel.dispatch('state:temporary',True,source='pedal')
        self.panel.dispatch('state:temporary',False,source='key:A')
        self.assertEqual(self.window.active_state,'temporary')
        self.panel.dispatch('state:temporary',False,source='pedal')
        self.assertEqual(self.window.active_state,'base')
        self.assertEqual(self.project.character_path.read_bytes(),before)

    def test_eye_overrides_restore_still_held_eye(self):
        self.panel.dispatch('eyes_closed',True)
        self.panel.dispatch('eyes_left',True)
        self.panel.dispatch('eyes_left',False)
        self.assertEqual(self.window.ui.eyePreviewCombo.currentData(),'closed')
        self.panel.dispatch('eyes_closed',False)
        self.assertIsNone(self.window.ui.eyePreviewCombo.currentData())

    def test_refresh_keeps_state_and_does_not_end_voice_ptt(self):
        self.project.character['states'].update(base={'label':'Base'},temporary={'label':'Temporal'})
        self.window.activate_visual_state('base')
        self.panel.dispatch('state:temporary',True)
        with patch.object(self.window.runtime,'release') as release:
            self.window.refresh_devices()
        self.assertEqual(self.window.active_state,'temporary')
        release.assert_not_called()

    def test_changing_port_resets_received_signal_evidence(self):
        self.panel._received=True
        self.panel.apply()
        self.assertFalse(self.panel._received)

    def test_missing_channel_does_not_become_mix(self):
        # Isolate invalid channel selection from missing-device validation.
        for combo in (self.window.ui.showCombo, self.window.ui.outputCombo):
            combo.setCurrentIndex(combo.findData('__none__'))
        self.window.ui.micCombo.addItem('Entrada de prueba','3')
        self.window.ui.micCombo.setCurrentIndex(self.window.ui.micCombo.findData('3'))
        self.window.ui.micChannelCombo.setCurrentIndex(-1)
        before=dict(self.project.settings)
        with self.assertRaisesRegex(ValueError,'canal'):
            self.window.apply_audio()
        self.assertEqual(self.project.settings,before)

    def test_range_notes_do_not_perform_in_library(self):
        from cantante.midi.messages import MidiMessage
        self.project.character['states']['r']={'mouth_mode':'audio','mouth_levels':[{'min':0,'asset':next(iter(self.project.records)),'midi_note':60,'midi_channel':0}]}
        self.window.active_state='r'
        self.window.runtime.mode='face'
        with patch.object(self.window,'set_midi_layer') as change:
            self.panel.dispatch_range_note(MidiMessage('test','note',0,60,100))
        change.assert_not_called()
