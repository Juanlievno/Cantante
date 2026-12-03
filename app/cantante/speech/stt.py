"""Offline Spanish transcription using local Whisper.cpp or Vosk models."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import tempfile
from typing import Any, Callable
import wave

from cantante.errors import (
    ComponentMissingError,
    ComponentUnavailableError,
    UnsupportedAudioError,
)


class WhisperCppSTT:
    """Transcribe a PTT WAV through a local whisper.cpp executable."""

    def __init__(
        self,
        executable_path: Path,
        model_path: Path,
        *,
        run: Callable[..., Any] = subprocess.run,
        timeout_s: float = 12.0,
    ) -> None:
        self._executable_path = executable_path
        self._model_path = model_path
        self._run = run
        self._timeout_s = timeout_s

    def transcribe(self, path: Path) -> str:
        if not self._executable_path.is_file():
            raise ComponentMissingError(str(self._executable_path))
        if not self._model_path.is_file():
            raise ComponentMissingError(str(self._model_path))
        if not path.is_file():
            raise ComponentMissingError(str(path))

        try:
            with tempfile.TemporaryDirectory(prefix="cantante-whisper-") as temp_dir:
                output_prefix = Path(temp_dir) / "transcript"
                self._run(
                    [
                        str(self._executable_path),
                        "-m", str(self._model_path),
                        "-f", str(path),
                        "-l", "es",
                        "-otxt",
                        "-of", str(output_prefix),
                        "-np",
                        "-nt",
                    ],
                    check=True,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=self._timeout_s,
                )
                transcript_path = output_prefix.with_suffix(".txt")
                return transcript_path.read_text(encoding="utf-8").strip()
        except subprocess.TimeoutExpired as error:
            raise ComponentUnavailableError(f"Whisper superó {self._timeout_s:g} s; revisa el reconocimiento de voz") from error
        except (OSError, subprocess.SubprocessError, UnicodeError) as error:
            raise ComponentUnavailableError("whisper.cpp") from error


class PreferredSTT:
    """Try the selected recognizer, then its offline fallback if unavailable."""

    def __init__(self, primary: Any, fallback: Any) -> None:
        self._primary = primary
        self._fallback = fallback

    def transcribe(self, path: Path) -> str:
        try:
            return self._primary.transcribe(path)
        except (ComponentMissingError, ComponentUnavailableError):
            return self._fallback.transcribe(path)


class VoskSTT:
    def __init__(
        self,
        model_path: Path,
        *,
        model_factory: Callable[[str], Any] | None = None,
        recognizer_factory: Callable[[Any, int], Any] | None = None,
    ) -> None:
        self._model_path = model_path
        self._model_factory = model_factory
        self._recognizer_factory = recognizer_factory
        self._model: Any | None = None

    def transcribe(self, path: Path) -> str:
        if not self._model_path.is_dir():
            raise ComponentMissingError(str(self._model_path))
        try:
            model_factory, recognizer_factory = self._factories()
            if self._model is None:
                self._model = model_factory(str(self._model_path))
            with wave.open(str(path), "rb") as audio:
                if (
                    audio.getnchannels() != 1
                    or audio.getsampwidth() != 2
                    or audio.getframerate() != 16000
                ):
                    raise UnsupportedAudioError("STT requires a 16 kHz mono 16-bit WAV")
                recognizer = recognizer_factory(self._model, 16000)
                results: list[str] = []
                while frames := audio.readframes(4000):
                    if recognizer.AcceptWaveform(frames):
                        self._append_text(results, recognizer.Result())
                self._append_text(results, recognizer.FinalResult())
                return " ".join(results).strip()
        except (wave.Error, EOFError) as error:
            raise UnsupportedAudioError("STT requires a 16 kHz mono 16-bit WAV") from error
        except (ComponentMissingError, ComponentUnavailableError, UnsupportedAudioError):
            raise
        except Exception as error:
            # The native Vosk wrapper raises plain Exception for model/decoder failures.
            self._model = None
            raise ComponentUnavailableError("Vosk no pudo procesar el audio") from error

    def _factories(self) -> tuple[Callable[[str], Any], Callable[[Any, int], Any]]:
        if self._model_factory is not None and self._recognizer_factory is not None:
            return self._model_factory, self._recognizer_factory
        try:
            from vosk import KaldiRecognizer, Model
        except ImportError as error:
            raise ComponentMissingError("vosk") from error
        return self._model_factory or Model, self._recognizer_factory or KaldiRecognizer

    @staticmethod
    def _append_text(results: list[str], payload: str) -> None:
        try:
            text = json.loads(payload).get("text", "").strip()
        except (json.JSONDecodeError, AttributeError) as error:
            raise ComponentUnavailableError("vosk") from error
        if text:
            results.append(text)
