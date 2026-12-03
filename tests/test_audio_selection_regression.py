"""Audio selection survives enumeration changes, without physical devices."""
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from tests import test_qt_integration as qt


class AudioSelectionTests(unittest.TestCase):
    tearDown = qt.QtIntegrationTests.tearDown

    def setUp(self):
        qt.QtIntegrationTests.setUp(self)
        self.window.timer.stop()
        self.devices = [self.device('1', 'Mic elegido', True),
                        self.device('2', 'Salida elegida', False),
                        self.device('3', 'Otro mic', True)]
        self.patcher = patch.object(self.window.runtime, 'devices', side_effect=lambda: self.devices)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        for key, identity, label in [('conversation_input_device', '1', 'Mic elegido'),
                                     ('show_input_device', '1', 'Mic elegido'),
                                     ('voice_output_device', '2', 'Salida elegida')]:
            self.project.settings[key] = identity
            self.project.settings[key + '_label'] = label

    @staticmethod
    def device(identity, label, is_input):
        return (SimpleNamespace(id=identity, is_input=is_input, is_output=not is_input,
                                max_input_channels=2 if is_input else 0), label)

    def test_load_uses_saved_labels_not_last_enumerated_device(self):
        self.window.refresh_devices(preserve_choices=False)
        self.assertEqual(self.window.ui.micCombo.currentData(), '1')
        self.assertEqual(self.window.ui.showCombo.currentData(), '1')
        self.assertEqual(self.window.ui.outputCombo.currentData(), '2')

    def test_refresh_keeps_unsaved_choice_and_channel_after_renumbering(self):
        self.window.refresh_devices(preserve_choices=False)
        self.window.ui.micCombo.setCurrentIndex(self.window.ui.micCombo.findData('3'))
        channel = self.window.ui.micChannelCombo
        channel.setCurrentIndex(channel.findData('channels:1'))
        self.devices = [self.device('7', 'Otro mic', True),
                        self.device('9', 'Mic elegido', True),
                        self.device('8', 'Salida elegida', False)]
        self.window.refresh_devices()
        self.assertEqual(self.window.ui.micCombo.currentData(), '7')
        self.assertEqual(channel.currentData(), 'channels:1')
        self.assertEqual(self.project.settings['conversation_input_device'], '1')

    def test_missing_route_is_visible_disabled_and_blocks_apply_then_recovers(self):
        self.window.refresh_devices(preserve_choices=False)
        self.devices = self.devices[1:]
        self.window.refresh_devices()
        combo = self.window.ui.micCombo
        self.assertIn('Mic elegido', combo.currentText())
        self.assertEqual(combo.currentData(), '__missing__')
        self.assertFalse(combo.model().item(combo.currentIndex()).isEnabled())
        before = dict(self.project.settings)
        with self.assertRaisesRegex(ValueError, 'dispositivos disponibles'):
            self.window.apply_audio()
        self.assertEqual(before, self.project.settings)
        self.window.refresh_devices()
        self.devices.append(self.device('42', 'Mic elegido', True))
        self.window.refresh_devices()
        self.assertEqual(combo.currentData(), '42')

    def test_duplicate_labels_do_not_silently_select_first(self):
        self.devices.append(self.device('4', 'Mic elegido', True))
        self.window.refresh_devices(preserve_choices=False)
        self.assertEqual(self.window.ui.micCombo.currentData(), '__missing__')

    def test_show_without_audio_stays_without_audio(self):
        self.project.settings['show_input_device'] = '__none__'
        self.window.refresh_devices(preserve_choices=False)
        self.assertEqual(self.window.ui.showCombo.currentData(), '__none__')

