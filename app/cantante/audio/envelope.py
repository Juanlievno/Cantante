"""Read normalized amplitude blocks from a speech WAV."""

from __future__ import annotations

from array import array
import math
from pathlib import Path
import sys
import wave

from cantante.errors import UnsupportedAudioError


def normalize_speech_envelope(levels: list[float]) -> list[float]:
    """Calibrate mouth motion only; leave the speech WAV and RMS reader intact.

    A voiced 90th percentile keeps a single loud transient from suppressing
    ordinary syllables. Never attenuate strong speech, amplify more than 8x,
    or use a quiet noise floor to choose the gain. Blocks at or below 2% RMS
    stay closed even between amplified syllables.
    """
    voiced = sorted(level for level in levels if level >= 0.03)
    gain = 1.0
    if voiced:
        reference = voiced[math.ceil(len(voiced) * 0.9) - 1]
        gain = min(8.0, max(1.0, 0.8 / reference))
    return [0.0 if level <= 0.02 else min(1.0, level * gain) for level in levels]


def wav_envelope(path: Path, block_ms: int = 40) -> list[float]:
    if block_ms <= 0:
        raise ValueError("block_ms must be positive")
    try:
        with wave.open(str(path), "rb") as audio:
            if audio.getnchannels() != 1 or audio.getsampwidth() != 2:
                raise UnsupportedAudioError("audio must be mono 16-bit WAV")
            frames_per_block = max(1, audio.getframerate() * block_ms // 1000)
            result: list[float] = []
            while frames := audio.readframes(frames_per_block):
                samples = array("h")
                samples.frombytes(frames)
                if sys.byteorder == "big":
                    samples.byteswap()
                if not samples:
                    continue
                rms = math.sqrt(sum(value * value for value in samples) / len(samples))
                normalized = min(1.0, rms / (32768.0 / math.sqrt(2.0)))
                result.append(normalized)
            return result
    except (wave.Error, EOFError) as error:
        raise UnsupportedAudioError("audio must be mono 16-bit WAV") from error
