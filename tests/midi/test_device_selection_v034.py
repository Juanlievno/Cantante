from __future__ import annotations

import unittest

from cantante.midi.service import MidiService


class FakeInput:
    def __init__(self, index: int, events=None):
        self.index = index
        self.closed = False
        self._events = list(events or [])

    def close(self):
        self.closed = True

    def poll(self):
        return bool(self._events)

    def read(self, _count):
        events = self._events[:]
        self._events.clear()
        return events


class FakeMidi:
    def __init__(self, devices):
        self.devices = list(devices)
        self.inputs = []

    def init(self):
        pass

    def quit(self):
        pass

    def get_count(self):
        return len(self.devices)

    def get_device_info(self, index):
        return self.devices[index]

    def Input(self, index):
        events = []
        if index == 1:
            events = [([0x9F, 60, 100, 0], 123)]
        value = FakeInput(index, events)
        self.inputs.append(value)
        return value


class MidiDetailedEnumerationTests(unittest.TestCase):
    def make_midi(self):
        return FakeMidi(
            [
                (b"MMSystem", b"Sliver MIDI", 1, 0, 0),
                (b"MMSystem", b"Sliver MIDI", 1, 0, 0),
                (b"MMSystem", b"", 1, 0, 0),
                (b"MMSystem", b"Output only", 0, 1, 0),
            ]
        )

    def test_enumeration_preserves_input_identity_and_human_labels(self):
        service = MidiService(midi=self.make_midi())
        self.assertEqual(len(service.input_ports), 3)
        first, second, unnamed = service.input_ports
        self.assertNotEqual(first.selector, second.selector)
        self.assertIn("Sliver MIDI", first.label)
        self.assertIn("MMSystem", first.label)
        self.assertIn("ID 0", first.label)
        self.assertIn("SIN NOMBRE", unnamed.label)
        self.assertIn("ID 2", unnamed.label)

    def test_exact_selector_opens_the_selected_duplicate_input(self):
        midi = self.make_midi()
        discovery = MidiService(midi=midi)
        selector = discovery.input_ports[1].selector
        discovery.close()

        service = MidiService(selector, midi=midi)
        self.assertEqual(service.selector, selector)
        self.assertEqual(service.port, "Sliver MIDI")
        self.assertEqual(midi.inputs[-1].index, 1)

    def test_legacy_name_still_opens_first_matching_input(self):
        midi = self.make_midi()
        service = MidiService("Sliver MIDI", midi=midi)
        self.assertEqual(service.port, "Sliver MIDI")
        self.assertEqual(midi.inputs[-1].index, 0)

    def test_poll_reads_from_selected_input_for_monitoring(self):
        midi = self.make_midi()
        discovery = MidiService(midi=midi)
        selector = discovery.input_ports[1].selector
        discovery.close()
        service = MidiService(selector, midi=midi)
        messages = service.poll()
        self.assertEqual(len(messages), 1)
        self.assertEqual((messages[0].port, messages[0].type, messages[0].number), ("Sliver MIDI", "note", 60))


if __name__ == "__main__":
    unittest.main()
