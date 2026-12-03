import unittest
from unittest.mock import patch
from types import SimpleNamespace
from tests import test_qt_integration as qt
from tests.midi.test_service_refresh import CachedMidi
from cantante.desktop.midi_panel import MidiPanel
from cantante.midi.service import MidiService


class RefreshButtonTests(unittest.TestCase):
    setUp=qt.QtIntegrationTests.setUp
    tearDown=qt.QtIntegrationTests.tearDown

    def install_midi(self):
        self.driver=CachedMidi()
        self.service=MidiService('__none__',midi=self.driver)
        with patch('cantante.desktop.midi_panel.MidiService',return_value=self.service):
            self.panel=self.window.midi=MidiPanel(self.window)

    def test_detects_new_port_without_changing_data_or_starting_it(self):
        self.install_midi()
        self.driver.devices=[(b'api',b'Connected later',1,0,0)]
        before=self.project.settings_path.read_bytes()
        with patch.object(self.window.runtime,'release') as release:
            qt.QTest.mouseClick(self.window.ui.refreshDevicesButton,qt.Qt.MouseButton.LeftButton)
        self.assertEqual(self.window.ui.midiCombo.count(),2)
        self.assertFalse(self.service.is_open)
        release.assert_not_called()
        self.assertEqual(self.project.settings_path.read_bytes(),before)

    def test_keeps_pending_choices_and_active_midi_connection(self):
        self.install_midi()
        self.driver.devices=[(b'api',b'First',1,0,0),(b'api',b'Second',1,0,0)]
        self.window.refresh_devices()
        self.window.ui.midiCombo.setCurrentIndex(1)
        self.panel.apply()
        active=self.service.selector
        self.window.ui.midiCombo.setCurrentIndex(2)
        pending=self.window.ui.midiCombo.currentData()
        device=SimpleNamespace(id='7',is_input=True,is_output=False,max_input_channels=2)
        with patch.object(self.window.runtime,'devices',return_value=[(device,'Test input')]):
            self.window.refresh_devices()
            self.window.ui.micCombo.setCurrentIndex(self.window.ui.micCombo.findData('7'))
            self.window.ui.micChannelCombo.setCurrentIndex(self.window.ui.micChannelCombo.findData('channels:1'))
            self.window.refresh_devices()
        self.assertEqual(self.window.ui.micCombo.currentData(),'7')
        self.assertEqual(self.window.ui.micChannelCombo.currentData(),'channels:1')
        self.assertEqual(self.window.ui.midiCombo.currentData(),pending)
        self.assertTrue(self.service.is_open)
        self.assertEqual(self.service.selector,active)

    def test_removed_active_port_is_not_replaced_by_another(self):
        self.install_midi()
        self.driver.devices=[(b'api',b'First',1,0,0)]
        self.window.refresh_devices()
        self.window.ui.midiCombo.setCurrentIndex(1)
        self.panel.apply()
        saved=self.project.settings.copy()
        self.driver.devices=[(b'api',b'Other',1,0,0)]
        self.window.refresh_devices()
        self.assertFalse(self.service.is_open)
        self.assertIsNone(self.window.ui.midiCombo.currentData())
        self.assertEqual(self.project.settings,saved)
