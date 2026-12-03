"""Keep WinMM inventory and its input IDs in the same fresh, owned process.

WinMM can retain removed virtual endpoints for the lifetime of a process,
even after PortMidi quit/init. A refresh replaces only this MIDI reader.
"""
import json
import os
import queue
import subprocess
import sys
import threading


class _Reader:
    def __init__(self):
        self.process = None
        self.devices = []

    def init(self):
        if self.process is not None:
            return
        env = dict(os.environ, PYGAME_HIDE_SUPPORT_PROMPT='1')
        self.process = subprocess.Popen(
            [sys.executable, '-B', '-m', 'cantante.midi.windows_inventory'],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding='utf-8', env=env, creationflags=subprocess.CREATE_NO_WINDOW)
        self.replies = queue.Queue()
        self.events = queue.Queue()
        stream, replies, events = self.process.stdout, self.replies, self.events
        def receive():
            try:
                for line in stream:
                    value = json.loads(line)
                    (events if 'events' in value or 'input_error' in value else replies).put(value)
            except Exception as error:
                replies.put({'error':str(error)})
            finally:
                replies.put({'error':'El lector MIDI se cerró.'})
                events.put({'error':'El lector MIDI se cerró.'})
        self.reader = threading.Thread(target=receive, daemon=True)
        self.reader.start()
        try:
            self.devices = self._result()
        except Exception:
            self.quit()
            raise

    def _result(self):
        try:
            reply = self.replies.get(timeout=5)
        except queue.Empty:
            raise RuntimeError('El lector MIDI no respondió.') from None
        if 'error' in reply:
            raise RuntimeError(reply['error'])
        return reply['result']

    def request(self, operation, **arguments):
        if self.process is None or self.process.poll() is not None:
            raise RuntimeError('El lector MIDI no está disponible.')
        self.process.stdin.write(json.dumps(dict(operation=operation, **arguments))+'\n')
        self.process.stdin.flush()
        return self._result()

    def quit(self):
        process, self.process = self.process, None
        if process is None:
            return
        try:
            process.stdin.close()  # EOF closes the input and PortMidi in the child.
        finally:
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.terminate()
                process.wait(timeout=3)
            self.reader.join(timeout=1)
            process.stdout.close()
            self.devices = []

    def get_count(self):
        return len(self.devices)

    def get_device_info(self, index):
        return self.devices[index]

class WindowsMidi:
    """Refreshing discovery never closes the reader that owns an active input."""
    def __init__(self):
        self.inventory = None
        self.input_reader = None

    def init(self):
        if self.inventory is None:
            self.refresh_inventory()

    def refresh_inventory(self):
        fresh = _Reader()
        fresh.init()
        previous, self.inventory = self.inventory, fresh
        if previous is not None and previous is not self.input_reader:
            previous.quit()

    def quit(self):
        readers = {r for r in (self.inventory,self.input_reader) if r is not None}
        self.inventory = self.input_reader = None
        for reader in readers:
            reader.quit()

    def get_count(self):
        return self.inventory.get_count()

    def get_device_info(self,index):
        return self.inventory.get_device_info(index)

    def Input(self,index):
        reader = self.inventory
        while not reader.events.empty():
            reader.events.get_nowait()
        reader.request('open',index=index)
        self.input_reader = reader
        return _Input(self,reader)


class _Input:
    def __init__(self, driver, reader):
        self.driver, self.reader = driver, reader
        self.pending = []

    def poll(self):
        if not self.pending:
            try:
                message = self.reader.events.get_nowait()
            except queue.Empty:
                return False
            error = message.get('error') or message.get('input_error')
            if error:
                raise RuntimeError(error)
            self.pending = message['events']
        return bool(self.pending)

    def read(self, count):
        result, self.pending = self.pending[:count], self.pending[count:]
        return result

    def close(self):
        try:
            self.reader.request('close')
        finally:
            if self.driver.input_reader is self.reader:
                self.driver.input_reader = None
            if self.reader is not self.driver.inventory:
                self.reader.quit()


def main():
    import pygame.midi as midi
    from .service import _text
    stream = None
    commands = queue.Queue()
    def receive_commands():
        try:
            for line in sys.stdin:
                commands.put(json.loads(line))
        finally:
            commands.put(None)
    def reply(value=None, error=None):
        print(json.dumps({'error':str(error)} if error else {'result':value}), flush=True)
    try:
        midi.init()
        devices = []
        for index in range(midi.get_count()):
            info = midi.get_device_info(index)
            devices.append([_text(info[0]), _text(info[1]), *info[2:]] if info else None)
        reply(devices)
        threading.Thread(target=receive_commands,daemon=True).start()
        while True:
            try:
                command = commands.get(timeout=.002 if stream is not None else None)
            except queue.Empty:
                command = {}
            if command is None:
                break
            try:
                if not command:
                    if stream is not None and stream.poll():
                        print(json.dumps({'events':stream.read(32)}),flush=True)
                    continue
                operation = command['operation']
                value = None
                if operation in ('open', 'close'):
                    if stream is not None:
                        stream.close()
                        stream = None
                    if operation == 'open':
                        stream = midi.Input(command['index'])
                else:
                    raise ValueError('Operación MIDI desconocida.')
                reply(value)
            except Exception as error:
                if command:
                    reply(error=error)
                else:
                    print(json.dumps({'input_error':str(error)}),flush=True)
                    if stream is not None:
                        stream.close()
                        stream = None
    except Exception as error:
        reply(error=error)
    finally:
        if stream is not None:
            stream.close()
        midi.quit()


if __name__ == '__main__':
    main()
