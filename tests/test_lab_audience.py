import asyncio
import unittest
from pathlib import Path
from cantante.streaming.client import VoiceClient
from cantante.conversation.streaming_controller import StreamingConversation
from cantante.face.animator import FaceAnimator


class Client:
    def __init__(self): self.messages=[]
    def command(self,value): self.messages.append(value)


class AudienceTests(unittest.TestCase):
    def test_ptt_and_text_do_not_send_recipient_instructions(self):
        c=StreamingConversation(Path('.'),{'audience':'public','audience_instructions':{'public':'Habla al público','direct':'Responde a la persona'}},FaceAnimator())
        c.ready=c.input_ready=True
        c.client=Client()
        c.press()
        self.assertEqual(c.client.messages[0],{'type':'ptt_start'})
        c.release()
        c.submit_text('Hola')
        self.assertEqual(c.client.messages[-1],{'type':'text','text':'Hola'})

    def test_queued_recording_contains_only_audio_as_in_original_lab(self):
        c=VoiceClient({})
        c.outgoing=asyncio.Queue()
        c._response_pending=True
        c._command({'type':'ptt_start','instruction':'Público'})
        c._input_pcm(b'\x01\x02'*320)
        c._command({'type':'ptt_end'})
        self.assertEqual(len(c._pending[0][0]),3)

    def test_connection_includes_selected_rules_in_personality_without_editing_it(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        from cantante.desktop.runtime import Runtime
        original='Mi personalidad, mis palabras.'
        settings={'system_prompt':original,'audience':'public',
                  'audience_instructions':{'direct':'Regla privada','public':'Regla pública'}}
        runtime=Runtime(SimpleNamespace(root=Path('.'),settings=settings))
        with patch.object(runtime,'device_id',return_value='default'):
            conversation=runtime.ensure_conversation()
        self.assertEqual(conversation.settings['prompt'],original+'\n\nRegla pública')
        self.assertEqual(settings['system_prompt'],original)

    def test_starting_capture_does_not_enqueue_a_text_instruction(self):
        c=VoiceClient({})
        c.outgoing=asyncio.Queue()
        c._command({'type':'ptt_start','instruction':'No enviar esto'})
        pcm=b'\x01\x02'*320
        c._input_pcm(pcm)
        self.assertEqual(c.outgoing.get_nowait(),pcm)
        self.assertTrue(c.outgoing.empty())

if __name__=='__main__': unittest.main()
