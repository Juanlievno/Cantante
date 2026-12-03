from __future__ import annotations
import unittest
from cantante.midi.mappings import MappingStore, MidiMapping
from cantante.midi.messages import MidiMessage


class MappingRetargetTests(unittest.TestCase):
    def test_retarget_moves_only_old_selected_port(self):
        store = MappingStore((
            MidiMapping("eyes_closed", "momentary", MidiMessage("Old", "note", 15, 37, 127)),
            MidiMapping("mouth_closed", "momentary", MidiMessage("Other", "note", 15, 41, 127)),
        ))
        store.retarget_port("Old", "New")
        self.assertEqual(store.mapping_for("eyes_closed").message.port, "New")
        self.assertEqual(store.mapping_for("mouth_closed").message.port, "Other")


if __name__ == "__main__": unittest.main()
