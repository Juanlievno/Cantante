"""Cross-platform MP3 to WAV decoding for neural TTS output."""
from __future__ import annotations

from pathlib import Path
import subprocess
import wave
from typing import Any, Callable

from cantante.errors import ComponentUnavailableError


def decode_mp3_to_wav(
    source: Path,
    output: Path,
    *,
    miniaudio_module: Any | None = None,
    run: Callable[..., Any] = subprocess.run,
) -> Path:
    """Decode Edge TTS MP3 to 16-bit WAV.

    Prefer the pure-Python wheel-backed ``miniaudio`` path on Windows.  Keep
    the historical mpg123 fallback so Linux behavior remains unchanged.
    """
    output.parent.mkdir(parents=True, exist_ok=True)
    if miniaudio_module is None:
        try:
            import miniaudio as miniaudio_module  # type: ignore[no-redef]
        except ImportError:
            miniaudio_module = None
    if miniaudio_module is not None:
        try:
            decoded=miniaudio_module.decode_file(
                str(source),
                output_format=miniaudio_module.SampleFormat.SIGNED16,
                nchannels=1,
                sample_rate=22050,
            )
            samples=decoded.samples
            raw=samples.tobytes() if hasattr(samples,'tobytes') else bytes(samples)
            with wave.open(str(output),'wb') as wav:
                wav.setnchannels(int(decoded.nchannels)); wav.setsampwidth(2); wav.setframerate(int(decoded.sample_rate)); wav.writeframes(raw)
            if output.is_file() and output.stat().st_size>44:
                return output
        except Exception:
            output.unlink(missing_ok=True)
    try:
        run(
            ['mpg123','-q','-w',str(output),str(source)],
            stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
            check=True,timeout=15.0,
        )
    except (FileNotFoundError,OSError,subprocess.SubprocessError) as error:
        output.unlink(missing_ok=True)
        raise ComponentUnavailableError('MP3 decoder unavailable') from error
    if not output.is_file() or output.stat().st_size<=44:
        raise ComponentUnavailableError('MP3 decoder produced no WAV audio')
    return output
