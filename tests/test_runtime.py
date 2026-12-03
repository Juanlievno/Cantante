from pathlib import Path
import tempfile
from threading import Event
import time
from types import SimpleNamespace
import unittest

from cantante.conversation.controller import ConversationController
from cantante.desktop.runtime import Runtime
from cantante.face.animator import FaceAnimator, RuntimeState


class Playback:
    def __init__(self):
        self.playing = False
        self.starts = []

    def start(self, path):
        self.starts.append(path)
        self.playing = True

    def stop(self):
        self.playing = False

    def is_playing(self):
        return self.playing

    def position_ms(self):
        return 40


class ConversationTests(unittest.TestCase):
    def make_controller(self, client):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        playback = Playback()
        capture = SimpleNamespace(start=lambda path: None, stop=lambda: Path('capture.wav'))
        controller = ConversationController(capture=capture, stt=SimpleNamespace(transcribe=lambda p: 'hola'),
            llama_server=None, llama_client=client, tts=SimpleNamespace(synthesize=lambda text, path: path),
            playback=playback, envelope=lambda p: [0.01, 0.4, 0.5, 0.45], animator=FaceAnimator(),
            work_root=Path(self.temp.name))
        self.addCleanup(controller.close)
        return controller, playback

    def until(self, controller, predicate):
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            snapshot = controller.tick(100)
            if predicate(snapshot):
                return snapshot
            time.sleep(0.005)
        self.fail('La transición de conversación no llegó en dos segundos')

    def test_text_reaches_speaking_and_animates_then_interrupt_stops_playback(self):
        controller, playback = self.make_controller(SimpleNamespace(reply=lambda text, history: 'Hola, ¿cómo estás?'))
        controller.submit_text('hola')
        snapshot = self.until(controller, lambda s: s.state == RuntimeState.SPEAKING)
        self.assertEqual(snapshot.face.mouth, 'open')
        self.assertEqual(controller.last_user, 'hola')
        self.assertEqual(controller.last_answer, 'Hola, ¿cómo estás?')
        controller.interrupt()
        self.assertFalse(playback.playing)
        self.assertEqual(controller.state, RuntimeState.IDLE)

    def test_cancelled_network_result_never_starts_audio(self):
        started, release = Event(), Event()
        def reply(text, history):
            started.set()
            release.wait(2)
            return 'respuesta tardía'
        controller, playback = self.make_controller(SimpleNamespace(reply=reply))
        controller.submit_text('hola')
        self.assertTrue(started.wait(1))
        controller.interrupt()
        release.set()
        controller.close()
        controller.tick(200)
        self.assertEqual(playback.starts, [])

    def test_sessions_have_separate_audio_folders_and_remove_them_on_close(self):
        controller, playback = self.make_controller(SimpleNamespace(reply=lambda *args: 'hola'))
        directory = controller._work_root
        self.assertTrue(directory.is_dir())
        self.assertNotEqual(directory, Path(self.temp.name))
        (directory / 'capture.wav').write_bytes(b'private test recording')
        controller.close()
        self.assertFalse(directory.exists())

    def test_ptt_capture_follows_same_pipeline(self):
        controller, playback = self.make_controller(SimpleNamespace(reply=lambda text, history: 'Te escucho'))
        controller.press()
        self.assertEqual(controller.state, RuntimeState.LISTENING)
        controller.release()
        self.until(controller, lambda s: s.state == RuntimeState.SPEAKING)
        self.assertEqual(controller.last_user, 'hola')

    def test_empty_transcription_keeps_show_paused_until_clarification_is_ready(self):
        started, release = Event(), Event()
        controller, playback = self.make_controller(SimpleNamespace(reply=lambda *args: self.fail('No debe consultar IA sin transcripción')))
        controller._stt = SimpleNamespace(transcribe=lambda path: '')
        def synthesize(text, path):
            self.assertNotIn('Juanfe', text)
            started.set()
            release.wait(2)
            return path
        controller._tts = SimpleNamespace(synthesize=synthesize)
        controller.press()
        controller.release()
        self.assertTrue(started.wait(1))
        self.until(controller, lambda s: s.state == RuntimeState.THINKING)
        release.set()
        self.until(controller, lambda s: s.state == RuntimeState.SPEAKING)


class RuntimeRouteTests(unittest.TestCase):
    def test_missing_saved_device_does_not_silently_capture_a_different_one(self):
        project = SimpleNamespace(root=Path('nonexistent'), settings={'conversation_input_device': '2',
            'conversation_input_device_label': 'Dispositivo eliminado [WASAPI]'})
        runtime = Runtime(project)
        runtime.devices = lambda: []
        with self.assertRaisesRegex(ValueError, 'desconectado'):
            runtime.device_id('conversation_input_device')

    def test_show_keeps_animating_when_ptt_is_rejected(self):
        stream = SimpleNamespace(start=lambda: None, stop=lambda: None, level=lambda: .7, error=None)
        backend = SimpleNamespace(level_input=lambda device, mode: stream)
        project = SimpleNamespace(root=Path('nonexistent'), settings={})
        runtime = Runtime(project, backend)
        runtime.set_mode('show')
        self.assertIsNotNone(runtime.level_input)
        # Native persistent voice now belongs to Conversation mode explicitly.
        # An incidental Space/MIDI PTT in SHOW must never steal its device.
        with self.assertRaisesRegex(ValueError, 'Selecciona Conversación'):
            runtime.press()
        self.assertIs(runtime.level_input, stream)
        self.assertIsNone(runtime.conversation)
        face, status, error, level, busy = runtime.tick()
        self.assertEqual(status, 'SHOW')
        self.assertEqual(face.mouth, 'open')
        runtime.close()
