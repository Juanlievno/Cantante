from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from cantante.face.animator import FaceAnimator, RuntimeState


class AdapterTests(unittest.TestCase):
    def controller(self):
        from cantante.conversation.streaming_controller import StreamingConversation
        return StreamingConversation(Path('.'), {'prompt':'mi personalidad'}, FaceAnimator(), host=Mock())

    def test_audio_animates_before_any_transcription(self):
        c = self.controller()
        c._on_event({'type':'ready'})
        c._on_event({'type':'level','value':.9})
        snapshot = c.tick(100)
        self.assertEqual(snapshot.state, RuntimeState.SPEAKING)
        self.assertEqual(snapshot.face.mouth, 'open')
        self.assertEqual(c.last_answer, '')
        self.assertEqual(snapshot.audio_level, .9)

    def test_ptt_requires_ready_connection_and_retains_playback(self):
        c = self.controller()
        with self.assertRaisesRegex(ValueError, 'Conecta'):
            c.press()
        c.client = Mock()
        c._on_event({'type':'ready'})
        c._on_event({'type':'level','value':.8})
        c.press(); c.press(); c.release(); c.release()
        self.assertEqual([x.args[0] for x in c.client.command.call_args_list], [{'type':'ptt_start'},{'type':'ptt_end'}])
        self.assertEqual(c.tick(100).audio_level,.8)

    def test_changing_to_show_requests_audio_release_without_closing_voice(self):
        from cantante.desktop.runtime import Runtime
        calls=[]
        stream=SimpleNamespace(start=lambda:calls.append('show'),stop=lambda:None)
        runtime=Runtime(SimpleNamespace(root=Path('.'),settings={}),SimpleNamespace(level_input=lambda *a:stream))
        voice=runtime.conversation=SimpleNamespace(is_streaming=True, audio_active=True,
            set_audio_active=lambda active:calls.append(('audio',active)), close=lambda:calls.append('voice_closed'))
        runtime.set_mode('show')
        self.assertEqual(calls,[('audio',False)])
        self.assertIs(runtime.conversation,voice)

    def test_runtime_uses_editable_prompt_and_saved_routes_without_extra_rules(self):
        from cantante.desktop.runtime import Runtime
        project=SimpleNamespace(root=Path('.'),settings={'conversation_provider':'gemini','system_prompt':'solo mi prompt',
                               'conversation_channel_mode':'right'})
        runtime=Runtime(project,Mock())
        with patch('cantante.conversation.streaming_controller.StreamingConversation') as cls:
            runtime.ensure_conversation()
        settings=cls.call_args.args[1]
        self.assertEqual(settings['prompt'],'solo mi prompt')
        self.assertEqual(settings['channel_selection'],'right')
        self.assertIsNone(settings['input_device'])

    def test_missing_key_does_not_start_host_or_resolve_devices(self):
        from cantante.desktop.runtime import Runtime
        runtime=Runtime(SimpleNamespace(root=Path('.'),settings={}),Mock())
        with patch('cantante.desktop.runtime.load_key', return_value=''), patch.object(runtime,'ensure_conversation') as create:
            with self.assertRaisesRegex(ValueError,'Falta la clave'):
                runtime.connect_conversation()
            create.assert_not_called()

    def test_close_stops_client_before_owned_host(self):
        c=self.controller()
        calls=[]
        c.client=Mock()
        c.client.shutdown.side_effect=lambda:calls.append('client-stop')
        c.client.wait.side_effect=lambda timeout:calls.append('client-joined') or True
        c.host.close.side_effect=lambda:calls.append('host-stop')
        c.close()
        self.assertEqual(calls,['client-stop','client-joined','host-stop'])
        c._on_event({'type':'ready'})
        self.assertFalse(c.ready)

    def test_missing_microphone_keeps_text_but_rejects_ptt(self):
        c=self.controller()
        c.client=Mock()
        c._on_event({'type':'ready','input_ready':False})
        with self.assertRaisesRegex(ValueError,'micrófono'):
            c.press()
        c.submit_text('Hola')
        c.client.command.assert_called_once_with({'type':'text','text':'Hola'})

    def test_show_ptt_and_text_rejection_leave_input_running(self):
        from cantante.desktop.runtime import Runtime
        runtime=Runtime(SimpleNamespace(root=Path('.'),settings={}),Mock())
        runtime.mode='show'
        with patch.object(runtime,'stop_level') as stop, patch.object(runtime,'ensure_conversation') as create:
            for action in (runtime.press,lambda:runtime.send('Hola')):
                with self.assertRaisesRegex(ValueError,'Selecciona Conversación'):
                    action()
            stop.assert_not_called()
            create.assert_not_called()

    def test_slow_client_close_can_be_retried_without_forgetting_host(self):
        c=self.controller()
        client=c.client=Mock()
        client.wait.side_effect=[False,True]
        with self.assertRaisesRegex(RuntimeError,'cerrando'):
            c.close()
        self.assertIs(c.client,client)
        c.host.close.assert_not_called()
        c.close()
        c.host.close.assert_called_once()
