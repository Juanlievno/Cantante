"""Bounded, thread-safe PCM playback. No utterance/file completion dependency."""
from array import array
from threading import Lock
import math

class PCMQueue:
    def __init__(self, sample_rate=24000, max_seconds=12):
        self._data = bytearray()
        self._lock = Lock()
        self.limit = int(sample_rate * 2 * max_seconds)

    @property
    def pending_bytes(self):
        with self._lock:
            return len(self._data)

    def push(self, data):
        if len(data) % 2:
            raise ValueError('PCM16 requiere un número par de bytes')
        with self._lock:
            if len(self._data) + len(data) > self.limit:
                self._data.clear()
                raise BufferError('Audio atrasado: se detuvo la cola para no acumular latencia. Reconecta.')
            self._data.extend(data)

    def clear(self):
        with self._lock:
            self._data.clear()

    def read(self, frames):
        n = frames * 2
        with self._lock:
            data = bytes(self._data[:n])
            del self._data[:n]
        samples = array('h', data)
        level = math.sqrt(sum(x*x for x in samples) / len(samples)) / 32768 if samples else 0.0
        return data + bytes(n - len(data)), level
