from __future__ import annotations
from pathlib import Path
import sys
import types
import tempfile
import unittest

try:
    import pygame  # type: ignore  # noqa: F401
except ModuleNotFoundError:
    pygame = types.ModuleType("pygame")
    pygame.Surface = object; pygame.SRCALPHA = 1; pygame.error = RuntimeError
    sys.modules["pygame"] = pygame

from cantante.conversation.controller import ConversationController
from cantante.face.animator import FaceAnimator


class Capture:
    def start(self, path): self.path = path
    def stop(self): return getattr(self, "path", Path("capture.wav"))
class Playback:
    def stop(self): pass
    def is_playing(self): return False
    def position_ms(self): return 0
class Never:
    def transcribe(self, path): return ""
    def reply(self, *args): return ""
    def synthesize(self, *args): return Path("speech.wav")


class ConversationLayerOverrideTests(unittest.TestCase):
    def make(self, root):
        return ConversationController(
            capture=Capture(), stt=Never(), llama_server=None, llama_client=Never(),
            tts=Never(), playback=Playback(), envelope=lambda p: [],
            animator=FaceAnimator(), work_root=Path(root),
        )

    def test_eyes_override_is_visible_in_conversation_face(self):
        with tempfile.TemporaryDirectory() as root:
            controller = self.make(root)
            try:
                controller.set_eyes_override("closed")
                self.assertEqual(controller.tick(100).face.eyes, "closed")
                controller.clear_eyes_override()
                self.assertEqual(controller.tick(200).face.eyes, "center")
            finally:
                controller.close()

    def test_mouth_override_is_independent_in_conversation_face(self):
        with tempfile.TemporaryDirectory() as root:
            controller = self.make(root)
            try:
                controller.set_mouth_override("open")
                face = controller.tick(100).face
                self.assertEqual(face.eyes, "center")
                self.assertEqual(face.mouth, "open")
            finally:
                controller.close()


if __name__ == "__main__":
    unittest.main()
