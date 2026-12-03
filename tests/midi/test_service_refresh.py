import unittest
from cantante.midi.service import MidiService

class FakeInput:
    def __init__(self,index): self.index=index; self.closed=False
    def close(self): self.closed=True
    def poll(self): return False
    def read(self,n): return []

class FakeMidi:
    def __init__(self):
        self.devices=[(b'api',b'Keyboard MIDI',1,0,0)]
        self.inputs=[]; self.init_calls=0; self.quit_calls=0
    def init(self): self.init_calls+=1
    def quit(self): self.quit_calls+=1
    def get_count(self): return len(self.devices)
    def get_device_info(self,index): return self.devices[index]
    def Input(self,index):
        value=FakeInput(index); self.inputs.append(value); return value

class CachedMidi(FakeMidi):
    """PortMidi retains its inventory until the subsystem is reinitialized."""
    def __init__(self):
        super().__init__()
        self.devices=[]
        self.snapshot=None
    def init(self):
        if self.snapshot is None:
            self.snapshot=list(self.devices)
    def quit(self):
        self.snapshot=None
    def get_count(self): return len(self.snapshot)
    def get_device_info(self,index): return self.snapshot[index]

class MidiRefreshTests(unittest.TestCase):
    def test_refresh_detects_ports_added_after_startup_and_removes_disconnected(self):
        midi=CachedMidi()
        service=MidiService('__none__',midi=midi)
        self.assertEqual(service.ports,())
        midi.devices.append((b'api',b'New live port',1,0,0))
        service.refresh('__none__')
        self.assertEqual(service.ports,('New live port',))
        self.assertFalse(service.is_open)
        midi.devices.clear()
        service.refresh('__none__')
        self.assertEqual(service.ports,())

    def test_refresh_reenumerates_devices_and_reopens_selected_port(self):
        midi=FakeMidi(); service=MidiService('Keyboard MIDI',midi=midi)
        self.assertEqual(service.ports,('Keyboard MIDI',)); self.assertEqual(service.port,'Keyboard MIDI')
        midi.devices.append((b'api',b'Fast Track Pro MIDI',1,0,0))
        service.refresh('Fast Track Pro MIDI')
        self.assertEqual(service.ports,('Keyboard MIDI','Fast Track Pro MIDI'))
        self.assertEqual(service.port,'Fast Track Pro MIDI')
        self.assertTrue(midi.inputs[0].closed)

if __name__=='__main__': unittest.main()
