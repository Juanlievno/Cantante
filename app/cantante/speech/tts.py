"""Speech synthesis for Cantante: Salomé neural online, eSpeak offline fallback."""

from __future__ import annotations

from pathlib import Path
import os
import subprocess
import sys
from typing import Any, Callable

from cantante.errors import ComponentMissingError, ComponentUnavailableError
from cantante.audio.decode import decode_mp3_to_wav


class EspeakTTS:
    def __init__(self, *, popen: Callable[..., Any] = subprocess.Popen) -> None:
        self._popen = popen

    def synthesize(self, text: str, output: Path) -> Path:
        clean_text = text.strip()
        if not clean_text:
            raise ValueError("TTS text cannot be empty")
        output.parent.mkdir(parents=True, exist_ok=True)
        command = [
            "espeak-ng",
            "-v",
            "es",
            "-s",
            "155",
            "-w",
            str(output),
            clean_text,
        ]
        try:
            process = self._popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except FileNotFoundError as error:
            raise ComponentMissingError("espeak-ng") from error

        returncode = 0
        try:
            returncode = process.wait(timeout=30.0)
        except subprocess.TimeoutExpired:
            process.terminate()
            try:
                returncode = process.wait(timeout=1.0)
            except subprocess.TimeoutExpired:
                process.kill()
                returncode = process.wait()
        if returncode:
            raise ComponentUnavailableError("espeak-ng")
        return output


class NaturalTTS:
    """Use Edge TTS Salomé and transparently fall back to eSpeak.

    Edge TTS produces MP3. Cantante needs mono 16-bit WAV for the
    amplitude envelope and playback, so a cross-platform decoder converts
    the neural audio before the controller sees it.
    """

    VOICE = "es-CO-SalomeNeural"
    RATE = "-5%"
    PITCH = "-3Hz"

    def __init__(
        self,
        *,
        run: Callable[..., Any] = subprocess.run,
        fallback: EspeakTTS | None = None,
        python: str | None = None,
    ) -> None:
        self._run = run
        self._fallback = fallback or EspeakTTS()
        self._python = python or sys.executable

    def synthesize(self, text: str, output: Path) -> Path:
        clean_text = text.strip()
        if not clean_text:
            raise ValueError("TTS text cannot be empty")
        output.parent.mkdir(parents=True, exist_ok=True)
        mp3_path = output.with_suffix(".edge.mp3")
        mp3_path.unlink(missing_ok=True)
        output.unlink(missing_ok=True)

        try:
            self._run(
                [
                    self._python,
                    "-m",
                    "edge_tts",
                    "--voice",
                    self.VOICE,
                    f"--rate={self.RATE}",
                    f"--pitch={self.PITCH}",
                    "--text",
                    clean_text,
                    "--write-media",
                    str(mp3_path),
                ],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=True,
                timeout=25.0,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0,
            )
            decode_mp3_to_wav(mp3_path, output, run=self._run)
            if not output.is_file() or output.stat().st_size <= 44:
                raise ComponentUnavailableError("Edge TTS produced no WAV audio")
            return output
        except (FileNotFoundError, OSError, subprocess.SubprocessError, ComponentUnavailableError) as error:
            output.unlink(missing_ok=True)
            print(
                f"[Cantante] Edge TTS no disponible; usando eSpeak: {type(error).__name__}",
                file=sys.stderr,
                flush=True,
            )
            return self._fallback.synthesize(clean_text, output)
        finally:
            mp3_path.unlink(missing_ok=True)
