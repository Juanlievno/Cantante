"""Independent visual overrides for eyes and mouth.

This module is deliberately transport- and renderer-agnostic.  It stores
logical layer names and can apply them to any FaceState-compatible object
without importing Pygame.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TypeVar


FaceStateT = TypeVar("FaceStateT")


@dataclass
class FaceOverrideState:
    """Independent eye/mouth overrides layered over a runtime face state."""

    eyes: str | None = None
    mouth: str | None = None

    def set_eyes(self, name: str) -> None:
        self.eyes = name

    def clear_eyes(self) -> None:
        self.eyes = None

    def set_mouth(self, name: str) -> None:
        self.mouth = name

    def clear_mouth(self) -> None:
        self.mouth = None

    def clear(self) -> None:
        self.eyes = None
        self.mouth = None

    def apply(self, base: FaceStateT) -> FaceStateT:
        """Return *base* with only the active logical layers replaced."""
        state_type = type(base)
        return state_type(
            self.eyes if self.eyes is not None else base.eyes,
            self.mouth if self.mouth is not None else base.mouth,
        )
