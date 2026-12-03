"""Native streaming contract; no microphone, provider or API key used."""
import asyncio
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch
import importlib.util
import socket
import tempfile
import time
import threading

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))
# Allows exercising the copied baseline before its package imports are migrated.
sys.path.insert(0, str(ROOT / 'app/cantante/streaming'))
from cantante.streaming.client import VoiceClient
from cantante.streaming import live_service


class MicAvailabilityTests(unittest.TestCase):
    def setUp(self):
        self.client = VoiceClient({})
        self.client.outgoing = asyncio.Queue()
        self.events = []
        self.client.event.connect(self.events.append)


    def drain(self):
        values = []
        while not self.client.outgoing.empty():
            values.append(self.client.outgoing.get_nowait())
        return values


    def test_failed_microphone_remains_visible_after_ready_and_blocks_empty_ptt(self):
        import sounddevice as sd
        def device_info(device, kind):
            if kind == 'input':
                raise sd.PortAudioError('micrófono ausente')
            return {'default_samplerate': 24000}
        with patch('cantante.streaming.client.sd.query_devices', side_effect=device_info), patch('cantante.streaming.client.sd.check_output_settings'), patch('cantante.streaming.client.sd.RawOutputStream'):
            self.client._handle_server_event(dict(type='ready'))
        self.assertEqual(self.events[-1]['type'], 'status')
        self.assertIn('Micrófono no disponible', self.events[-1]['text'])
        ready = next(v for v in self.events if v['type'] == 'ready')
        self.assertFalse(ready['input_ready'])
        self.client._command(dict(type='ptt_start'))
        self.assertFalse(self.client._talk)
        self.assertEqual(self.drain(), [])





# Original manual activity tests replaced by test_reference_turn_completion and test_lab_contract.


class HostTests(unittest.TestCase):
    def test_host_exists_and_rejects_start_after_close(self):
        self.assertIsNotNone(importlib.util.find_spec('cantante.streaming.host'))
        from cantante.streaming.host import BackendHost
        host = BackendHost(ROOT)
        host.close()
        with self.assertRaisesRegex(RuntimeError, 'cerrad'):
            host.start()

    def test_occupied_port_is_not_reused_or_terminated(self):
        self.assertIsNotNone(importlib.util.find_spec('cantante.streaming.host'))
        from cantante.streaming.host import BackendHost
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0))
            listener.listen()
            with tempfile.TemporaryDirectory() as folder:
                host = BackendHost(Path(folder))
                with patch.object(host, 'port', listener.getsockname()[1]):
                    with self.assertRaisesRegex(RuntimeError, 'ocupado'):
                        host.start()
                    host.close()
                    self.assertGreaterEqual(listener.fileno(), 0)

    def test_close_while_process_is_spawning_cannot_leak_owned_child(self):
        from cantante.streaming.host import BackendHost
        entered, release = threading.Event(), threading.Event()
        errors = []
        class Child:
            pid = 123456789
            stopped = False
            def poll(self):
                return 0 if self.stopped else None
            def terminate(self):
                self.stopped = True
            def wait(self, timeout):
                return 0
        child = Child()
        def spawn(*args, **kwargs):
            entered.set()
            release.wait(2)
            return child
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            python = root / '.venv/Scripts/python.exe'
            python.parent.mkdir(parents=True)
            python.touch()
            host = BackendHost(root)
            def start():
                try:
                    host.start()
                except RuntimeError as exc:
                    errors.append(str(exc))
            with patch.object(host, 'port', 0), patch('cantante.streaming.host.subprocess.Popen', side_effect=spawn), patch('cantante.streaming.host.subprocess.run') as terminate_tree:
                starter = threading.Thread(target=start)
                starter.start()
                self.assertTrue(entered.wait(2))
                closer = threading.Thread(target=host.close)
                closer.start()
                release.set()
                starter.join(2)
                closer.join(2)
                self.assertFalse(starter.is_alive())
                self.assertFalse(closer.is_alive())
                self.assertTrue(child.stopped)
                self.assertTrue(errors)
                self.assertEqual(terminate_tree.call_args.args[0], ['taskkill', '/PID', str(child.pid), '/T', '/F'])


if __name__ == '__main__':
    unittest.main()
