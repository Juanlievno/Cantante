"""Exercise the actual setup sent over WebSocket, without Google calls."""
import json
import unittest
from types import SimpleNamespace
from cantante.desktop.runtime import Runtime
from cantante.conversation.credentials import save_key
from tools import test_gemini_candidate as protocol


class ConciseLiveTests(unittest.TestCase):
    setUp = protocol.GeminiProtocolTests.setUp

    def request_setup(self):
        save_key(self.root, 'fake-test-key')
        project = SimpleNamespace(root=self.root, settings={
            'system_prompt': 'Soy Synthia. Mi banda se llama Horizonte.'})
        runtime = Runtime(project)
        self.addCleanup(runtime.close)
        received = []
        def handler(ws):
            received.append(json.loads(ws.recv())['setup'])
            ws.send('{"setupComplete":{}}')
        with protocol.server_for(handler) as connector:
            client = runtime.gemini_client()
            client._connect = connector
            client.check_connection()
        self.assertEqual(project.settings['system_prompt'],
                         'Soy Synthia. Mi banda se llama Horizonte.')
        return received[0]

    def test_live_request_disables_thinking_without_cutting_audio_budget(self):
        config = self.request_setup()['generationConfig']
        self.assertEqual(config.get('thinkingConfig'), {'thinkingBudget': 0})
        self.assertEqual(config['maxOutputTokens'], 2048)
        self.assertEqual(config['responseModalities'], ['AUDIO'])

    def test_runtime_sends_concise_policy_and_preserves_personality_and_cues(self):
        prompt = self.request_setup()['systemInstruction']['parts'][0]['text']
        personality = 'Soy Synthia. Mi banda se llama Horizonte.'
        self.assertTrue(prompt.startswith(personality))
        self.assertIn('10 a 25 palabras', prompt)
        self.assertIn('La mención de la señal', prompt)
        self.assertIn('[ESPERAR]', prompt)
        self.assertLess(len(prompt) - len(personality), 1000)
