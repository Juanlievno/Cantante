"""Deterministic runtime animation states for the layered face."""

from __future__ import annotations

import random
from enum import Enum

from cantante.control.overrides import FaceOverrideState

from .renderer import FaceState


class RuntimeState(str, Enum):
    """The activity currently represented by the face."""

    IDLE = "idle"
    LISTENING = "listening"
    TRANSCRIBING = "transcribing"
    THINKING = "thinking"
    SPEAKING = "speaking"
    QUIET = "quiet"
    SHOW = "show"


class FaceAnimator:
    """Select face layers from runtime state, time, and normalized RMS audio."""

    def __init__(self, rng: random.Random | None = None) -> None:
        self._rng = rng if rng is not None else random.Random()
        self._mode: RuntimeState | None = None
        self._mode_started_ms = 0
        self._next_blink_ms = 0
        self._blink_until_ms = 0
        self._next_gaze_ms = 0
        self._gaze_until_ms = 0
        self._gaze_eyes = "center"
        self._override: tuple[FaceState, int] | None = None
        self._layer_overrides = FaceOverrideState()

    def update(
        self,
        now_ms: int,
        mode: RuntimeState,
        audio_level: float = 0.0,
    ) -> FaceState:
        """Return the face appropriate for the supplied monotonic timestamp."""
        if mode != self._mode:
            self._mode = mode
            self._mode_started_ms = now_ms
            if mode in (RuntimeState.IDLE, RuntimeState.QUIET, RuntimeState.SHOW):
                self._start_idle(now_ms)

        state = self._state_for_mode(now_ms, mode, audio_level)
        override = self._active_override(now_ms)
        if override is not None:
            if mode is RuntimeState.SPEAKING:
                state = FaceState(override.eyes, state.mouth)
            else:
                state = override
        return self._layer_overrides.apply(state)

    def update_show(self, now_ms: int, mouth: str) -> FaceState:
        """Use a calibrated SHOW mouth while keeping eye animation/overrides."""
        if self._mode is not RuntimeState.SHOW:
            self._mode = RuntimeState.SHOW
            self._mode_started_ms = now_ms
            self._start_idle(now_ms)
        return self._layer_overrides.apply(FaceState(self._idle_eyes(now_ms), mouth))

    def set_override(self, state: FaceState, until_ms: int) -> None:
        """Use *state* in preference to runtime animation until *until_ms*."""
        self._override = (state, until_ms)

    def clear_override(self) -> None:
        """Clear legacy full-face override and any independent layer overrides."""
        self._override = None
        self._layer_overrides.clear()

    def set_eyes_override(self, name: str) -> None:
        """Force only the eye layer until explicitly released."""
        self._layer_overrides.set_eyes(name)

    def clear_eyes_override(self) -> None:
        """Return eye control to the current runtime animation."""
        self._layer_overrides.clear_eyes()

    def set_mouth_override(self, name: str) -> None:
        """Force only the mouth layer until explicitly released."""
        self._layer_overrides.set_mouth(name)

    def clear_mouth_override(self) -> None:
        """Return mouth control to the current runtime/audio state."""
        self._layer_overrides.clear_mouth()

    def _state_for_mode(
        self, now_ms: int, mode: RuntimeState, audio_level: float
    ) -> FaceState:
        if mode is RuntimeState.IDLE:
            return FaceState(self._idle_eyes(now_ms), "closed")
        if mode is RuntimeState.QUIET:
            return FaceState(self._idle_eyes(now_ms), "closed")
        if mode is RuntimeState.SHOW:
            return FaceState(self._idle_eyes(now_ms), self._speaking_mouth(audio_level))
        if mode is RuntimeState.LISTENING:
            return FaceState("center", "closed")
        if mode is RuntimeState.TRANSCRIBING:
            eyes = "center" if self._phase(now_ms, 700) == 0 else "closed"
            return FaceState(eyes, "closed")
        if mode is RuntimeState.THINKING:
            eyes = "left" if self._phase(now_ms, 900) == 0 else "right"
            return FaceState(eyes, "closed")
        if mode is RuntimeState.SPEAKING:
            return FaceState("center", self._speaking_mouth(audio_level))
        raise ValueError(f"Unsupported runtime state: {mode!r}")

    def _start_idle(self, now_ms: int) -> None:
        self._blink_until_ms = now_ms
        self._gaze_until_ms = now_ms
        self._gaze_eyes = "center"
        self._next_blink_ms = now_ms + self._rng.randint(2500, 6000)
        self._next_gaze_ms = now_ms + self._rng.randint(3000, 8000)

    def _idle_eyes(self, now_ms: int) -> str:
        if now_ms >= self._next_blink_ms:
            self._blink_until_ms = now_ms + 120
            self._next_blink_ms = now_ms + self._rng.randint(2500, 6000)
        if now_ms >= self._next_gaze_ms:
            self._gaze_until_ms = now_ms + self._rng.randint(500, 1400)
            self._gaze_eyes = self._rng.choice(("left", "right"))
            self._next_gaze_ms = now_ms + self._rng.randint(3000, 8000)
        if now_ms < self._blink_until_ms:
            return "closed"
        if now_ms < self._gaze_until_ms:
            return self._gaze_eyes
        return "center"

    def _phase(self, now_ms: int, period_ms: int) -> int:
        return (now_ms - self._mode_started_ms) // period_ms % 2

    @staticmethod
    def _speaking_mouth(audio_level: float) -> str:
        if audio_level < 0.15:
            return "closed"
        if audio_level < 0.55:
            return "base"
        return "open"

    def _active_override(self, now_ms: int) -> FaceState | None:
        if self._override is None:
            return None
        state, until_ms = self._override
        if now_ms >= until_ms:
            self._override = None
            return None
        return state
