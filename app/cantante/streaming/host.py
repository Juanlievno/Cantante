"""Own the private voice server; no provider connection or audio device at start."""
import json
import os
from pathlib import Path
import socket
import subprocess
import threading
import time
import uuid
from urllib.request import ProxyHandler, build_opener




class BackendHost:
    def __init__(self, root):
        self.root = Path(root).resolve()
        with socket.socket() as available:
            available.bind(('127.0.0.1', 0))
            self.port = available.getsockname()[1]
        self._child = None
        self._closed = threading.Event()
        self._lock = threading.Lock()
        self._token = uuid.uuid4().hex

    def start(self):
        """Blocking: call from a worker. Raises instead of adopting another server."""
        if self._closed.is_set():
            raise RuntimeError('El motor de voz está cerrado.')
        with socket.socket() as probe:
            probe.settimeout(.25)
            if probe.connect_ex(('127.0.0.1', self.port)) == 0:
                raise RuntimeError(f'El puerto {self.port} está ocupado. Cierra la otra instancia de Cantante Lab.')
        python = self.root / '.venv' / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
        if not python.is_file():
            raise RuntimeError('Falta el entorno Python propio de Cantante Lab. Ejecuta su instalador.')
        logs = self.root / 'runtime'
        logs.mkdir(exist_ok=True)
        env = dict(os.environ, PYTHONPATH=str(self.root / 'app'), PYTHONUTF8='1',
                   PYTHONDONTWRITEBYTECODE='1', CANTANTE_HOST_TOKEN=self._token, CANTANTE_PORT=str(self.port))
        try:
            # close() cannot race between the final closed check and Popen assignment.
            with self._lock:
                if self._closed.is_set():
                    raise RuntimeError('El motor de voz está cerrado.')
                with (logs / 'streaming-server.log').open('ab') as log:
                    self._child = subprocess.Popen(
                        [str(python), '-B', '-m', 'cantante.streaming.server'], cwd=self.root,
                        env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                        creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
            opener = build_opener(ProxyHandler({}))
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                if self._closed.is_set():
                    raise RuntimeError('El motor de voz está cerrado.')
                if self._child.poll() is not None:
                    raise RuntimeError('El motor de voz no pudo iniciar. Revisa runtime/streaming-server.log.')
                try:
                    with opener.open(f'http://127.0.0.1:{self.port}/healthz', timeout=.35) as response:
                        health = json.load(response)
                    if health.get('app') == 'Cantante-Lab-Integrado' and health.get('instance') == self._token:
                        if self._closed.is_set():
                            raise RuntimeError('El motor de voz está cerrado.')
                        return f'ws://127.0.0.1:{self.port}/ws/cantante'
                except (OSError, ValueError):
                    pass
                self._closed.wait(.08)
            raise TimeoutError('El motor local no inició en 20 segundos. Revisa runtime/streaming-server.log.')
        except BaseException:
            self.close()
            raise

    def close(self):
        """Only terminate the child created here, including cancellation during start."""
        self._closed.set()
        with self._lock:
            child = self._child
            if child is None:
                return
            if child.poll() is None:
                if os.name == 'nt':
                    # Windows' venv executable is a launcher with a real Python
                    # child. Terminate this owned tree before its root exits.
                    try:
                        subprocess.run(['taskkill', '/PID', str(child.pid), '/T', '/F'],
                                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL, timeout=3,
                                       creationflags=subprocess.CREATE_NO_WINDOW)
                    except (OSError, subprocess.TimeoutExpired):
                        pass
                if child.poll() is None:
                    child.terminate()
                try:
                    child.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait(timeout=2)
