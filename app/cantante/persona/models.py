from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SynthiaContext:
    user_name: str = "Juanfe"
    drummer_name: str = "Ari"
    ari_present: bool = True
    guest_name: str = "Laura"
    laura_present: bool = False
    synthia_role: str = "tecladista virtual y corista"
