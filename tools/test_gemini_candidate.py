"""Protocol contract tests; loopback server, never a real API key or Google call."""
import base64
from contextlib import contextmanager
import json
from pathlib import Path
import tempfile
from threading import Thread, Event
import time
import unittest
import wave

from websockets.sync.client import connect
from websockets.sync.server import serve
from cantante.conversation.gemini_live import GeminiLiveClient

KEY = 'fake-key-for-loopback-only'
PCM = b'\x00\x10' * 2400

@contextmanager
def server_for(handler):
    failures = []
    def checked(ws):
        try:
            handler(ws)
        except Exception as error:
            failures.append(error)
    with serve(checked, '127.0.0.1', 0) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        url = f'ws://127.0.0.1:{server.socket.getsockname()[1]}'
        def connector(endpoint, **options):
            return connect(url, **options)
        yield connector
        server.shutdown()
        thread.join(2)
    if failures:
        raise failures[0]

def response(ws, user='Hola Synthia'):
    ws.send(json.dumps({'serverContent': {'inputTranscription': {'text': user}}}))
    ws.send(json.dumps({'serverContent': {'modelTurn': {'parts': [
        {'inlineData': {'mimeType': 'audio/pcm;rate=24000', 'data': base64.b64encode(PCM).decode()}}
    ]}, 'outputTranscription': {'text': 'Hola, te escucho.'}}}))
    ws.send(json.dumps({'serverContent': {'generationComplete': True}}))
    ws.send(json.dumps({'serverContent': {'turnComplete': True}}))

class GeminiProtocolTests(unittest.TestCase):
    def test_wait_reply_without_audio_is_accepted_without_creating_a_wav(self):
        def handler(ws):
            ws.recv(); ws.send('{"setupComplete":{}}'); ws.recv()
            ws.send(json.dumps({'serverContent': {'outputTranscription': {'text': '[ESPERAR]'}, 'turnComplete': True}}))
        with server_for(handler) as connector:
            result = self.client(connector).respond('Espera la señal', [], self.output)
        self.assertEqual(result.text, '[ESPERAR]')
        self.assertFalse(self.output.exists())

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.output = self.root / 'reply.wav'

    def client(self, connector, **kw):
        return GeminiLiveClient(api_key=KEY, system_prompt='Habla español.', connector=connector, **kw)

    def test_text_setup_headers_history_and_pcm_output(self):
        from cantante.llm.client import Turn
        def handler(ws):
            self.assertEqual(ws.request.headers['x-goog-api-key'], KEY)
            self.assertNotIn(KEY, ws.request.path)
            setup = json.loads(ws.recv())['setup']
            self.assertEqual(setup['generationConfig']['responseModalities'], ['AUDIO'])
            self.assertTrue(setup['realtimeInputConfig']['automaticActivityDetection']['disabled'])
            self.assertIn('Habla español.', str(setup['systemInstruction']))
            self.assertIn('inputAudioTranscription', setup)
            ws.send('{"setupComplete":{}}')
            request = json.loads(ws.recv())['clientContent']
            self.assertTrue(request['turnComplete'])
            self.assertEqual([t['role'] for t in request['turns']], ['user', 'model', 'user'])
            self.assertEqual(request['turns'][-1]['parts'][0]['text'], 'Hola')
            response(ws)
        with server_for(handler) as connector:
            result = self.client(connector).respond('Hola', [Turn('user', 'Antes'), Turn('assistant', 'Sí')], self.output)
        self.assertEqual(result.user_text, 'Hola')
        self.assertEqual(result.text, 'Hola, te escucho.')
        with wave.open(str(self.output), 'rb') as wav:
            self.assertEqual((wav.getnchannels(), wav.getsampwidth(), wav.getframerate()), (1, 2, 24000))
            self.assertEqual(wav.readframes(wav.getnframes()), PCM)

    def test_ptt_sends_pcm_with_explicit_activity_boundaries(self):
        path = self.root / 'capture.wav'
        mic_pcm = b'\x01\x02' * 1600
        with wave.open(str(path), 'wb') as wav:
            wav.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
            wav.writeframes(mic_pcm)
        def handler(ws):
            json.loads(ws.recv())
            ws.send('{"setupComplete":{}}')
            self.assertIn('activityStart', json.loads(ws.recv())['realtimeInput'])
            chunks = []
            while True:
                part = json.loads(ws.recv())['realtimeInput']
                if 'activityEnd' in part:
                    break
                self.assertEqual(part['audio']['mimeType'], 'audio/pcm;rate=16000')
                chunks.append(base64.b64decode(part['audio']['data']))
            self.assertEqual(b''.join(chunks), mic_pcm)
            response(ws)
        with server_for(handler) as connector:
            result = self.client(connector).respond(path, [], self.output)
        self.assertEqual(result.user_text, 'Hola Synthia')

    def test_quota_errors_are_explicit_and_never_retried_or_leak_key(self):
        calls = []
        def handler(ws):
            calls.append(1)
            ws.recv()
            ws.send(json.dumps({'error': {'code': 429, 'message': 'RESOURCE_EXHAUSTED ' + KEY}}))
        with server_for(handler) as connector:
            with self.assertRaises(ValueError) as caught:
                self.client(connector).check_connection()
        self.assertIn('cuota', str(caught.exception).lower())
        self.assertNotIn(KEY, str(caught.exception))
        self.assertEqual(len(calls), 1)
        self.assertFalse(self.output.exists())

    def test_diagnostic_only_sets_up_session_without_sending_audio(self):
        def handler(ws):
            self.assertIn('setup', json.loads(ws.recv()))
            ws.send('{"setupComplete":{}}')
            from websockets.exceptions import ConnectionClosed
            with self.assertRaises(ConnectionClosed):
                ws.recv(timeout=2)
        with server_for(handler) as connector:
            self.client(connector).check_connection()

    def test_cancellation_closes_socket_without_playable_file(self):
        cancel, connected = Event(), Event()
        def handler(ws):
            ws.recv(); ws.send('{"setupComplete":{}}'); ws.recv()
            connected.set()
            from websockets.exceptions import ConnectionClosed
            with self.assertRaises(ConnectionClosed):
                ws.recv(timeout=2)
        with server_for(handler) as connector:
            def trigger():
                connected.wait(1); cancel.set()
            Thread(target=trigger, daemon=True).start()
            started = time.monotonic()
            with self.assertRaises(ValueError):
                self.client(connector).respond('Hola', [], self.output, cancelled=cancel.is_set)
            self.assertLess(time.monotonic() - started, 2)
        self.assertFalse(self.output.exists())

    def test_empty_response_does_not_create_wav(self):
        def handler(ws):
            ws.recv(); ws.send('{"setupComplete":{}}'); ws.recv()
            ws.send('{"serverContent":{"turnComplete":true}}')
        with server_for(handler) as connector:
            with self.assertRaisesRegex(ValueError, 'audio'):
                self.client(connector).respond('Hola', [], self.output)
        self.assertFalse(self.output.exists())

    def test_missing_key_never_opens_network(self):
        def forbidden(*args, **kwargs):
            self.fail('No debe abrir la red sin clave')
        with self.assertRaisesRegex(ValueError, 'clave'):
            GeminiLiveClient(api_key='', system_prompt='Español', connector=forbidden).check_connection()

    def test_malformed_capture_is_rejected_before_network(self):
        path = self.root / 'bad.wav'
        path.write_bytes(b'not a wave')
        def forbidden(*args, **kwargs):
            self.fail('No debe enviar una captura inválida')
        with self.assertRaisesRegex(ValueError, 'WAV'):
            self.client(forbidden).respond(path, [], self.output)

    def test_timeout_does_not_leave_an_audio_file(self):
        def handler(ws):
            ws.recv(); ws.send('{"setupComplete":{}}'); ws.recv()
            from websockets.exceptions import ConnectionClosed
            with self.assertRaises(ConnectionClosed):
                ws.recv(timeout=2)
        with server_for(handler) as connector:
            with self.assertRaisesRegex(ValueError, 'tiempo de espera'):
                self.client(connector, timeout=0.2).respond('Hola', [], self.output)
        self.assertFalse(self.output.exists())

    def test_complete_voice_returns_without_waiting_for_server_playback(self):
        def handler(ws):
            ws.recv(); ws.send('{"setupComplete":{}}'); ws.recv()
            ws.send(json.dumps({'serverContent': {
                'modelTurn': {'parts': [{'inlineData': {'mimeType': 'audio/pcm;rate=24000',
                    'data': base64.b64encode(PCM).decode()}}]},
                'outputTranscription': {'text': 'Respuesta completa.'}, 'generationComplete': True}}))
            from websockets.exceptions import ConnectionClosed
            with self.assertRaises(ConnectionClosed):
                ws.recv(timeout=2)
        with server_for(handler) as connector:
            reply = self.client(connector, timeout=0.5).respond('Hola', [], self.output)
        self.assertEqual(reply.text, 'Respuesta completa.')
        self.assertTrue(self.output.exists())

    def test_audio_rejection_reconnects_once_preserving_history_and_input(self):
        from cantante.llm.client import Turn
        path = self.root / 'capture.wav'
        with wave.open(str(path), 'wb') as wav:
            wav.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
            wav.writeframes(b'\x01\x02' * 18000)
        requests = []
        def handler(ws):
            setup = json.loads(ws.recv())
            ws.send('{"setupComplete":{}}')
            request = [json.loads(ws.recv())]
            self.assertEqual(request[0]['clientContent']['turns'][0]['parts'][0]['text'], 'Antes')
            self.assertFalse(request[0]['clientContent']['turnComplete'])
            while 'activityEnd' not in request[-1].get('realtimeInput', {}):
                request.append(json.loads(ws.recv()))
            requests.append((setup, request))
            if len(requests) == 1:
                # Partial audio must not survive the failed session.
                ws.send(json.dumps({'serverContent': {'modelTurn': {'parts': [
                    {'inlineData': {'mimeType': 'audio/pcm;rate=24000', 'data': 'AAAAAA=='}}]}}}))
                ws.close(1007, 'The audio content type (CONTENT_TYPE_AUDIO) is not supported for this model configuration.')
            else:
                response(ws)
        with server_for(handler) as connector:
            reply = self.client(connector).respond(path, [Turn('user', 'Antes'), Turn('assistant', 'Sí')], self.output)
        self.assertEqual(len(requests), 2)
        self.assertEqual(requests[0], requests[1])
        self.assertEqual(reply.user_text, 'Hola Synthia')
        self.assertEqual(reply.text, 'Hola, te escucho.')
        with wave.open(str(self.output), 'rb') as wav:
            self.assertEqual(wav.readframes(wav.getnframes()), PCM)

    def test_persistent_audio_rejection_is_bounded_and_not_reported_as_bad_model(self):
        calls = []
        def handler(ws):
            calls.append(1)
            ws.recv(); ws.send('{"setupComplete":{}}'); ws.recv()
            ws.close(1007, 'The audio content type (CONTENT_TYPE_AUDIO) is not supported for this model configuration.')
        with server_for(handler) as connector:
            with self.assertRaises(ValueError) as caught:
                self.client(connector).respond('Hola', [], self.output)
        self.assertEqual(len(calls), 2)
        self.assertNotIn('Modelo Gemini no disponible', str(caught.exception))
        self.assertIn('1007', str(caught.exception))
        self.assertFalse(self.output.exists())

    def test_error_formatting_is_idempotent_and_audio_specific(self):
        from cantante.conversation.gemini_live import safe_error
        error = safe_error('received 1007 CONTENT_TYPE_AUDIO not supported ' + KEY, KEY)
        self.assertNotIn('Modelo Gemini no disponible', error)
        self.assertNotIn(KEY, error)
        self.assertEqual(safe_error(error, KEY), error)

    def test_late_input_transcription_is_preserved_after_complete_voice(self):
        path = self.root / 'capture.wav'
        with wave.open(str(path), 'wb') as wav:
            wav.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
            wav.writeframes(b'\x01\x02' * 1600)
        def handler(ws):
            ws.recv(); ws.send('{"setupComplete":{}}')
            while 'activityEnd' not in json.loads(ws.recv()).get('realtimeInput', {}):
                pass
            ws.send(json.dumps({'serverContent': {
                'modelTurn': {'parts': [{'inlineData': {'mimeType': 'audio/pcm;rate=24000',
                    'data': base64.b64encode(PCM).decode()}}]},
                'outputTranscription': {'text': 'Te escucho.'}, 'generationComplete': True}}))
            ws.send('{"serverContent":{"inputTranscription":{"text":"Hola Synthia","finished":true}}}')
            from websockets.exceptions import ConnectionClosed
            with self.assertRaises(ConnectionClosed):
                ws.recv(timeout=2)
        with server_for(handler) as connector:
            reply = self.client(connector, timeout=0.5).respond(path, [], self.output)
        self.assertEqual(reply.user_text, 'Hola Synthia')
        self.assertEqual(reply.text, 'Te escucho.')

    def test_unrelated_1007_errors_are_not_retried(self):
        calls = []
        def handler(ws):
            calls.append(1)
            ws.recv(); ws.send('{"setupComplete":{}}'); ws.recv()
            ws.close(1007, 'Invalid request configuration')
        with server_for(handler) as connector:
            with self.assertRaises(ValueError):
                self.client(connector).respond('Hola', [], self.output)
        self.assertEqual(len(calls), 1)

    def test_cancelled_audio_error_does_not_reconnect(self):
        cancel = Event()
        calls = []
        def handler(ws):
            calls.append(1)
            ws.recv(); ws.send('{"setupComplete":{}}'); ws.recv()
            cancel.set()
            ws.close(1007, 'CONTENT_TYPE_AUDIO not supported')
        with server_for(handler) as connector:
            with self.assertRaisesRegex(ValueError, 'cancelada'):
                self.client(connector).respond('Hola', [], self.output, cancelled=cancel.is_set)
        self.assertEqual(len(calls), 1)

if __name__ == '__main__':
    unittest.main()
