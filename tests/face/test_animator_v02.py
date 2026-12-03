from __future__ import annotations

import random
import sys
import types
import unittest

try:
    import pygame  # type: ignore  # noqa: F401
except ModuleNotFoundError:
    sys.modules.setdefault("pygame", types.ModuleType("pygame"))

from cantante.face.animator import FaceAnimator, RuntimeState
from cantante.face.renderer import FaceState


class FixedRng(random.Random):
    def randint(self, a: int, b: int) -> int:
        # Deterministic: schedule blink/gaze at the earliest allowed time.
        return a

    def choice(self, seq):
        return seq[0]


class FaceAnimatorV02ModeTests(unittest.TestCase):
    def test_quiet_keeps_mouth_closed_but_eyes_remain_alive(self):
        animator = FaceAnimator(rng=FixedRng())
        initial = animator.update(0, RuntimeState.QUIET, 0.9)
        self.assertEqual(initial.mouth, "closed")
        self.assertEqual(initial.eyes, "center")

        blinking = animator.update(2500, RuntimeState.QUIET, 0.9)
        self.assertEqual(blinking.mouth, "closed")
        self.assertEqual(blinking.eyes, "closed")

    def test_show_uses_idle_eyes_and_audio_driven_mouth(self):
        animator = FaceAnimator(rng=FixedRng())
        self.assertEqual(
            animator.update(0, RuntimeState.SHOW, 0.0),
            FaceState("center", "closed"),
        )
        self.assertEqual(animator.update(100, RuntimeState.SHOW, 0.3).mouth, "base")
        self.assertEqual(animator.update(200, RuntimeState.SHOW, 0.8).mouth, "open")

    def test_show_eye_override_does_not_stop_audio_mouth(self):
        animator = FaceAnimator(rng=FixedRng())
        animator.set_eyes_override("closed")
        self.assertEqual(
            animator.update(100, RuntimeState.SHOW, 0.8),
            FaceState("closed", "open"),
        )

    def test_show_mouth_override_can_temporarily_replace_audio(self):
        animator = FaceAnimator(rng=FixedRng())
        animator.set_mouth_override("closed")
        self.assertEqual(animator.update(100, RuntimeState.SHOW, 0.8).mouth, "closed")
        animator.clear_mouth_override()
        self.assertEqual(animator.update(110, RuntimeState.SHOW, 0.8).mouth, "open")

    def test_existing_conversation_states_remain_unchanged(self):
        animator = FaceAnimator(rng=FixedRng())
        self.assertEqual(animator.update(0, RuntimeState.LISTENING), FaceState("center", "closed"))
        self.assertEqual(animator.update(0, RuntimeState.THINKING), FaceState("left", "closed"))
        self.assertEqual(animator.update(0, RuntimeState.SPEAKING, 0.8), FaceState("center", "open"))


if __name__ == "__main__":
    unittest.main()
