import queue
import unittest
import io
import json
import threading
from unittest.mock import patch
from types import SimpleNamespace
from cantante.midi.windows_inventory import _Input


class MidiWithoutScreenWait(unittest.TestCase):
    def reader(self):
        def request(*args,**kwargs):
            raise AssertionError('Receiving MIDI must not request or wait from the UI')
        return SimpleNamespace(events=queue.Queue(),request=request)

    def test_no_events_returns_immediately_without_request(self):
        stream=_Input(None,self.reader())
        self.assertFalse(stream.poll())

    def test_received_press_and_release_are_delivered_in_order(self):
        reader=self.reader()
        raw=[[[0x9F,60,100,0],1],[[0x8F,60,0,0],2]]
        reader.events.put({'events':raw})
        stream=_Input(None,reader)
        self.assertTrue(stream.poll())
        self.assertEqual(stream.read(32),raw)
        self.assertFalse(stream.poll())

    def test_reader_error_is_reported_without_waiting(self):
        reader=self.reader()
        reader.events.put({'error':'Dispositivo desconectado'})
        stream=_Input(None,reader)
        with self.assertRaisesRegex(RuntimeError,'desconectado'):
            stream.poll()

    def test_worker_pushes_messages_without_any_read_request(self):
        from cantante.midi.windows_inventory import main
        emitted=threading.Event()
        raw=[[[0x90,60,100,0],1],[[0x80,60,0,0],2]]
        class Commands:
            def __iter__(self):
                yield '{"operation":"open","index":0}\n'
                emitted.wait(2)
                yield '{"operation":"close"}\n'
        class Output(io.StringIO):
            def write(self, value):
                result=super().write(value)
                if '"events"' in value:
                    emitted.set()
                return result
        class Input:
            def __init__(self,*_): self.ready=True
            def poll(self): return self.ready
            def read(self,count): self.ready=False; return raw
            def close(self): pass
        output=Output()
        with patch('pygame.midi.init'), patch('pygame.midi.quit'), patch('pygame.midi.get_count',return_value=0), patch('pygame.midi.Input',Input):
            with patch('sys.stdin',Commands()),patch('sys.stdout',output):
                main()
        messages=[json.loads(line) for line in output.getvalue().splitlines()]
        self.assertIn({'events':raw},messages)
        self.assertFalse(any('error' in m for m in messages),messages)
