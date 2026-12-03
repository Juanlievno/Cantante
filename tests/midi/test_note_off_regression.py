from __future__ import annotations
import unittest

from cantante.midi.mappings import MappingStore, MidiMapping
from cantante.midi.messages import MidiMessage
from cantante.midi.service import MidiService


class NoteOffRegressionTests(unittest.TestCase):
    def service(self):
        service = object.__new__(MidiService)
        service._port = "Cantante"
        return service

    def test_real_note_off_release_velocity_is_normalized_to_release(self):
        message = self.service()._decode([0x8F, 37, 64, 0])
        self.assertEqual(message.value, 0)

    def test_real_note_off_releases_momentary_mapping(self):
        store = MappingStore((MidiMapping(
            "eyes_closed", "momentary", MidiMessage("Cantante", "note", 15, 37, 127)
        ),))
        message = self.service()._decode([0x8F, 37, 64, 0])
        self.assertEqual(store.dispatch(message), (("eyes_closed", False),))


if __name__ == "__main__":
    unittest.main()
