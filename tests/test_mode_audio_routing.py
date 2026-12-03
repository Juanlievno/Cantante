"""Mode routing with a persistent session; no physical devices or provider."""
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from cantante.desktop.runtime import Runtime
from cantante.conversation.streaming_controller import StreamingConversation
from cantante.face.animator import FaceAnimator, RuntimeState
from cantante.streaming.client import VoiceClient


class RoutingTests(unittest.TestCase):
    def setUp(self):
        self.stream = Mock(error=None)
        self.stream.level.return_value = .7
        self.runtime = Runtime(SimpleNamespace(root=Path('.'), settings={}),
                               SimpleNamespace(level_input=Mock(return_value=self.stream)))
        self.voice = StreamingConversation(Path('.'), {}, self.runtime.animator, host=Mock())
        self.voice.client = Mock()
        self.voice._on_event({'type': 'ready'})
        self.runtime.conversation = self.voice
        self.runtime.mode = 'conversation'

    def test_show_waits_for_audio_release_but_keeps_same_session_and_context(self):
        self.voice.last_user = 'Conversación anterior'
        client = self.voice.client
        self.runtime.set_mode('show')
        self.assertIs(self.runtime.conversation, self.voice)
        self.assertTrue(self.voice.ready)
        client.shutdown.assert_not_called()
        self.voice.host.close.assert_not_called()
        self.stream.start.assert_not_called()
        self.voice._on_event({'type':'audio_route', 'active':False, 'input_ready':False})
        self.runtime.tick()
        self.stream.start.assert_called_once()
        self.runtime.set_mode('conversation')
        self.stream.stop.assert_called_once()
        self.assertIs(self.runtime.conversation, self.voice)
        self.assertEqual(self.voice.last_user, 'Conversación anterior')
        self.assertEqual(client.command.call_args.args[0], {'type':'audio_active', 'enabled':True})

    def test_late_voice_events_do_not_stop_or_animate_show(self):
        self.runtime.set_mode('show')
        self.voice._on_event({'type':'audio_route', 'active':False, 'input_ready':False})
        self.voice._on_event({'type':'turn_start'})
        self.voice._on_event({'type':'level', 'value':.95})
        self.voice.mic_level = .99
        face, status, error, level, busy = self.runtime.tick()
        self.assertFalse(busy)
        self.assertEqual(level, .7)
        self.assertEqual(status, 'SHOW')
        self.stream.stop.assert_not_called()

    def test_return_cannot_record_until_microphone_reopens(self):
        self.assertTrue(hasattr(self.voice, 'set_audio_active'))
        self.voice.set_audio_active(False)
        self.voice._on_event({'type':'audio_route', 'active':False, 'input_ready':False})
        self.voice.set_audio_active(True)
        with self.assertRaises(ValueError):
            self.voice.press()
        self.voice._on_event({'type':'audio_route', 'active':True, 'input_ready':True})
        self.voice.press()
        self.assertEqual(self.voice.client.command.call_args.args[0], {'type':'ptt_start'})

    def test_show_midi_only_does_not_use_conversation_mic_level(self):
        self.runtime.project.settings['show_input_device'] = '__none__'
        self.runtime.set_mode('show')
        self.voice.mic_level = .99
        self.assertEqual(self.runtime.tick()[3], 0.)
        self.stream.start.assert_not_called()

    def test_changing_to_library_still_closes_voice(self):
        client = self.voice.client
        client.wait.return_value = True
        self.runtime.set_mode('face')
        self.assertIsNone(self.runtime.conversation)
        client.shutdown.assert_called_once()


class NativeRoutingTests(unittest.TestCase):
    def setUp(self):
        self.client = VoiceClient({})
        self.client.outgoing = asyncio.Queue()
        self.client.ws = Mock()
        self.client._server_ready = True
        self.events = []
        self.client.event.connect(self.events.append)

    def test_suspend_stops_devices_and_queue_without_closing_socket(self):
        stream = Mock()
        self.client._streams = [stream]
        self.client._pending.append(({'type':'text','text':'pendiente'}, 0))
        self.client._command({'type':'ptt_start'})
        self.client.playback.push(b'\x01\x01'*20)
        self.client._command({'type':'audio_active','enabled':False})
        stream.stop.assert_called_once()
        stream.close.assert_called_once()
        self.assertFalse(self.client._closing.is_set())
        self.assertIsNotNone(self.client.ws)
        self.assertEqual(self.client.playback.pending_bytes, 0)
        self.assertFalse(self.client._talk)
        self.assertFalse(self.client._pending)
        self.assertIn({'type':'audio_route','active':False,'input_ready':False}, self.events)

    def test_ready_while_in_show_does_not_open_voice_audio(self):
        self.client = VoiceClient({'audio_active': False})
        with patch.object(self.client, '_open_audio') as opened:
            self.client._handle_server_event({'type':'ready'})
        opened.assert_not_called()

    def test_paused_microphone_cannot_send_even_stale_packets_or_commands(self):
        self.client._command({'type':'audio_active','enabled':False})
        while not self.client.outgoing.empty():
            self.client.outgoing.get_nowait()
        self.client._command({'type':'ptt_start'})
        self.client._command({'type':'text','text':'no enviar'})
        self.client._input_pcm(b'\x01\x02'*320)
        self.assertFalse(self.client._talk)
        self.assertTrue(self.client.outgoing.empty())

    def test_resume_opens_audio_without_new_config_or_connection(self):
        self.client._command({'type':'audio_active','enabled':False})
        with patch.object(self.client, '_open_audio') as opened:
            self.client._command({'type':'audio_active','enabled':True})
        opened.assert_called_once()
        self.assertFalse(self.client._closing.is_set())
        self.assertIn({'type':'audio_route','active':True,'input_ready':True}, self.events)

    def test_cancelled_response_cannot_leak_after_return(self):
        self.assertTrue(hasattr(self.client, '_receive_audio'))
        self.client._command({'type':'audio_active','enabled':False})
        pcm = b'\x01\x02'*320
        self.client._receive_audio(pcm)
        with patch.object(self.client, '_open_audio'):
            self.client._command({'type':'audio_active','enabled':True})
        self.client._handle_server_event({'type':'turn_start'})
        self.client._receive_audio(pcm)
        self.assertEqual(self.client.playback.pending_bytes, 0)
        self.assertFalse(self.client._response_pending)
        self.client._command({'type':'ptt_start'})
        self.client._receive_audio(pcm)
        self.assertEqual(self.client.playback.pending_bytes, len(pcm))

    def test_failed_device_close_does_not_report_device_released(self):
        stream = Mock()
        stream.stop.side_effect = RuntimeError('driver ocupado')
        self.client._streams = [stream]
        self.client._command({'type':'audio_active','enabled':False})
        self.assertIn({'type':'audio_route','active':True,'input_ready':False}, self.events)
        self.assertIn(stream, self.client._streams)
        self.assertFalse(self.client._closing.is_set())

    def test_switch_during_recording_closes_audio_turn_before_leaving(self):
        self.client._command({'type':'ptt_start'})
        self.client._input_pcm(b'\x01\x02'*320)
        self.client._command({'type':'audio_active','enabled':False})
        outgoing = []
        while not self.client.outgoing.empty():
            outgoing.append(self.client.outgoing.get_nowait())
        self.assertEqual(outgoing[-2:], [{'type':'interrupt'}, {'type':'end_of_speech'}])

    def test_switch_after_release_does_not_leave_unfinished_silence_tail(self):
        self.client._command({'type':'ptt_start'})
        self.client._input_pcm(b'\x01\x02'*320)
        self.client._command({'type':'ptt_end'})
        self.client._command({'type':'audio_active','enabled':False})
        outgoing = []
        while not self.client.outgoing.empty():
            outgoing.append(self.client.outgoing.get_nowait())
        self.assertEqual(outgoing[-1], {'type':'end_of_speech'})


class QueuedRoutingTests(unittest.IsolatedAsyncioTestCase):
    async def test_switch_mid_replay_stops_queue_and_closes_input_once(self):
        configured, first_audio, ended = asyncio.Event(), asyncio.Event(), asyncio.Event()
        sent = []
        class Socket:
            async def send(self, value):
                value = json.loads(value) if isinstance(value, str) else value
                sent.append(value)
                if isinstance(value, bytes):
                    first_audio.set()
                elif value['type'] == 'config':
                    configured.set()
                elif value['type'] == 'end_of_speech':
                    ended.set()
            def __aiter__(self):
                return self
            async def __anext__(self):
                await asyncio.Future()
        class Connection:
            async def __aenter__(self):
                return Socket()
            async def __aexit__(self, *args):
                return False
        voice = VoiceClient({})
        with patch('cantante.streaming.client.connect', return_value=Connection()):
            task = asyncio.create_task(voice._session())
            try:
                await asyncio.wait_for(configured.wait(), 1)
                pcm = b'\x01\x02'*320
                voice._put(('replay', [pcm]*8, voice._send_epoch))
                await asyncio.wait_for(first_audio.wait(), 1)
                voice._command({'type':'audio_active','enabled':False})
                await asyncio.wait_for(ended.wait(), 1)
                self.assertEqual(sum(isinstance(x, bytes) for x in sent), 1)
                self.assertEqual(sent[-2:], [{'type':'interrupt'}, {'type':'end_of_speech'}])
            finally:
                voice.shutdown()
                await asyncio.gather(task, return_exceptions=True)


from tests import test_qt_integration as qt


class WindowRoutingTests(unittest.TestCase):
    setUp = qt.QtIntegrationTests.setUp
    tearDown = qt.QtIntegrationTests.tearDown

    def test_modes_roundtrip_keeps_session_and_ui_available(self):
        self.window.timer.stop()
        self.project.settings['show_input_device'] = '__none__'
        ui = self.window.ui
        ui.modeCombo.setCurrentIndex(ui.modeCombo.findData('conversation'))
        voice = StreamingConversation(self.root, {}, self.window.runtime.animator, host=Mock())
        voice.client = Mock()
        voice.client.wait.return_value = True
        voice._on_event({'type':'ready'})
        self.window.runtime.conversation = voice
        self.window.daily.poll()
        self.assertTrue(ui.talkButton.isEnabled())
        ui.modeCombo.setCurrentIndex(ui.modeCombo.findData('show'))
        self.assertIs(self.window.runtime.conversation, voice)
        self.assertFalse(ui.talkButton.isEnabled())
        self.assertTrue(ui.connectVoiceButton.isEnabled())
        self.assertEqual(ui.connectVoiceButton.text(), 'Desconectar voz')
        self.assertFalse(self.window.lab.audience.isEnabled())
        voice._on_event({'type':'audio_route','active':False,'input_ready':False})
        ui.modeCombo.setCurrentIndex(ui.modeCombo.findData('conversation'))
        self.assertFalse(ui.talkButton.isEnabled())
        voice._on_event({'type':'audio_route','active':True,'input_ready':True})
        self.window.daily.poll()
        self.assertTrue(ui.talkButton.isEnabled())
        voice.client.shutdown.assert_not_called()
        self.window.daily.connect_voice()
        self.assertIsNone(self.window.runtime.conversation)


if __name__ == '__main__':
    unittest.main()
