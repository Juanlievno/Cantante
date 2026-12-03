"""Deterministic server message order; no Google requests."""
import base64
import json
from pathlib import Path
import tempfile
import time
import unittest
import wave
from cantante.conversation.gemini_live import GeminiLiveClient

class Socket:
    def __init__(self, messages): self.messages = list(messages)
    def __enter__(self): return self
    def __exit__(self, *args): pass
    def send(self, message): pass
    def recv(self, timeout):
        if self.messages: return json.dumps(self.messages.pop(0))
        time.sleep(min(timeout, .005))
        raise TimeoutError()

def voice():
    return {'serverContent': {'generationComplete': True,
        'outputTranscription': {'text': 'Respuesta completa.'},
        'modelTurn': {'parts': [{'inlineData': {'mimeType': 'audio/pcm;rate=24000',
            'data': base64.b64encode(b'\0\1' * 2400).decode()}}]}}}

class TranscriptTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        self.root = Path(temp.name); self.source = self.root / 'capture.wav'; self.output = self.root / 'reply.wav'
        with wave.open(str(self.source), 'wb') as wav:
            wav.setparams((1, 2, 16000, 0, 'NONE', 'not compressed')); wav.writeframes(b'\0\1' * 1600)

    def client(self, messages, **kwargs):
        sock = Socket([{'setupComplete': {}}, *messages])
        return GeminiLiveClient(api_key='fake-test-key', system_prompt='Prueba',
            connector=lambda *a, **k: sock, timeout=.9, **kwargs)

    def test_fragment_after_generation_complete_is_not_lost(self):
        client = self.client([
            {'serverContent': {'inputTranscription': {'text': 'Presenta a '}}}, voice(),
            {'serverContent': {'inputTranscription': {'text': 'la banda después de la señal.', 'finished': True}}},
            {'serverContent': {'turnComplete': True}}])
        reply = client.respond(self.source, [], self.output)
        self.assertEqual(reply.user_text, 'Presenta a la banda después de la señal.')

    def test_transcript_after_turn_complete_is_not_lost(self):
        client = self.client([voice(), {'serverContent': {'turnComplete': True}},
            {'serverContent': {'inputTranscription': {'text': 'Instrucción tardía', 'finished': True}}}])
        reply = client.respond(self.source, [], self.output)
        self.assertEqual(reply.user_text, 'Instrucción tardía')

    def test_missing_input_text_keeps_received_audio_and_reports_phase(self):
        client = self.client([voice(), {'serverContent': {'turnComplete': True}}])
        try:
            client.respond(self.source, [], self.output)
        except ValueError as error:
            self.assertIn('transcripción', str(error).lower())
        else:
            self.fail('An audio turn without input text must stay recoverable, not succeed with empty context')
        self.assertTrue(self.output.exists(), 'Keep the already received audio for diagnosis/recovery')

    def test_usage_and_phases_are_recorded_without_transcript_or_key(self):
        path = self.root / 'diagnostics.jsonl'
        client = self.client([{'usageMetadata': {'totalTokenCount': 90, 'promptTokenCount': 40}}, voice()])
        self.assertTrue(hasattr(client, 'last_diagnostic'), 'Missing per-turn diagnostics')
        client.diagnostics_path = path
        phases = []; client.progress = phases.append
        reply = client.respond('texto privado de prueba', [], self.output)
        record = json.loads(path.read_text(encoding='utf-8').splitlines()[-1])
        self.assertEqual(record['usage']['totalTokenCount'], 90)
        self.assertTrue(record['audio_bytes'] > 0)
        self.assertIn('Conectando', phases)
        self.assertIn('Enviando', phases)
        self.assertNotIn('texto privado', path.read_text())
        self.assertNotIn('fake-test-key', path.read_text())
