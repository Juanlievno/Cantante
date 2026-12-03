"""UI-independent face selection shared with the migrated animation engine."""
from dataclasses import dataclass


@dataclass(frozen=True)
class FaceState:
    eyes: str
    mouth: str
