import asyncio
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from cantante.streaming.client import VoiceClient
from cantante.desktop.runtime import Runtime
from cantante.conversation.streaming_controller import StreamingConversation
from cantante.face.animator import FaceAnimator


class LabContract(unittest.TestCase):
    def test_voice_closes_exactly_like_successful_lab(self):
        client = VoiceClient({})
        client.outgoing = asyncio.Queue()
        client._command({'type':'ptt_start'})
        pcm = b'\x01\x02'*320
        client._input_pcm(pcm)
        client._command({'type':'ptt_end'})
        for _ in range(33):
            client._advance_turns()
        sent = []
        while not client.outgoing.empty():
            sent.append(client.outgoing.get_nowait())
        self.assertEqual(sent, [pcm] + [bytes(640)]*33 + [{'type':'end_of_speech'}])

    def test_show_without_audio_does_not_open_microphone(self):
        project = SimpleNamespace(root=Path(tempfile.gettempdir()),settings={'show_input_device':'__none__'})
        runtime = Runtime(project)
        with patch.object(runtime,'start_level',side_effect=AssertionError('No audio for MIDI-only SHOW')):
            runtime.set_mode('show')
            runtime.tick()
        self.assertEqual(runtime.mode,'show')

    def test_first_failure_reason_is_not_replaced_by_socket_close(self):
        c = StreamingConversation(Path('.'),{},FaceAnimator())
        c._on_event({'type':'error','message':'Causa original'})
        c._on_event({'type':'error','message':'received 1011; then sent 1011'})
        self.assertEqual(c.error,'Causa original')

    def test_profiles_have_real_persistence(self):
        from cantante.desktop import project
        self.assertTrue((Path(project.__file__).parent/'profiles.py').exists(), 'Missing profile persistence')


if __name__ == '__main__':
    unittest.main()


from tests import test_qt_integration as qt

class LabWindowTests(unittest.TestCase):
    setUp = qt.QtIntegrationTests.setUp
    tearDown = qt.QtIntegrationTests.tearDown

    def test_starts_in_library_without_active_audio_mode(self):
        self.assertTrue(self.window.ui.tabs.isVisible())
        self.assertEqual(self.window.runtime.mode,'face')
        self.assertFalse(self.window.ui.connectVoiceButton.isEnabled())

    def test_release_does_not_clear_saved_state(self):
        self.project.character['states']['test'] = {'label':'Test'}
        self.window.activate_visual_state('test')
        before = self.project.character_path.read_bytes()
        self.window.release_all()
        self.assertEqual(self.window.active_state,'test')
        self.assertEqual(self.project.character_path.read_bytes(),before)

    def test_disconnected_button_offers_reconnection(self):
        self.window.runtime.mode='conversation'
        self.window.runtime.conversation=SimpleNamespace(ready=False,error='falló',state=qt.RuntimeState.IDLE if hasattr(qt,'RuntimeState') else None)
        self.window.daily.poll()
        self.assertEqual(self.window.ui.connectVoiceButton.text(),'Reconectar voz')
        self.window.runtime.conversation=None

    def test_named_profile_restores_settings_and_states(self):
        from cantante.desktop.profiles import Profiles
        profiles=Profiles(self.project)
        self.project.settings['show_sensitivity']=1.23
        identity=profiles.save('Ensayo')
        snapshot=profiles.path.read_bytes()
        self.project.settings['show_sensitivity']=9.8
        self.window.release_layers()
        self.assertEqual(profiles.path.read_bytes(),snapshot)
        profiles.load(identity)
        self.assertEqual(self.project.settings['show_sensitivity'],1.23)
