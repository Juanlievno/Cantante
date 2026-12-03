from __future__ import annotations
import unittest
from cantante.midi.service import MidiService

class MidiDecodeTests(unittest.TestCase):
    def service(self):
        s=object.__new__(MidiService); s._port='Cantante'; return s
    def test_channel_16_program_change(self):
        m=self.service()._decode([0xCF,3,0,0])
        self.assertEqual((m.type,m.channel,m.number,m.value),('program',15,3,3))
    def test_note_off_is_zero_value_same_control(self):
        s=self.service(); on=s._decode([0x9F,37,100,0]); off=s._decode([0x8F,37,0,0])
        self.assertTrue(on.same_control(off)); self.assertEqual(off.value,0)
    def test_cc_is_decoded(self):
        m=self.service()._decode([0xBF,20,64,0]); self.assertEqual((m.type,m.channel,m.number,m.value),('cc',15,20,64))
if __name__=='__main__': unittest.main()
