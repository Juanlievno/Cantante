import json
import unittest

import requests

from cantante.errors import ComponentUnavailableError
from cantante.llm.client import GroqClient


class GroqErrorDetailTests(unittest.TestCase):
    def test_reasoning_only_response_is_not_spoken_as_none(self):
        response = requests.Response()
        response.status_code = 200
        response._content = json.dumps({'choices': [{'message': {'content': None, 'reasoning': 'private'},
                                                     'finish_reason': 'length'}]}).encode('utf-8')
        client = GroqClient(api_key='test-key', post=lambda *a, **k: response)
        with self.assertRaises(ComponentUnavailableError):
            client.reply('hola', ())

    def error_text(self, body):
        response = requests.Response()
        response.status_code = 404
        response._content = body.encode('utf-8')
        client = GroqClient(api_key='private-test-key', post=lambda *a, **k: response)
        with self.assertRaises(ComponentUnavailableError) as caught:
            client.reply('Prueba', ())
        return str(caught.exception)

    def test_http_error_preserves_message_and_code_beyond_160_characters(self):
        message = 'El modelo solicitado no está disponible. ' * 8 + 'DETALLE FINAL'
        text = self.error_text(json.dumps({'error': {
            'message': message, 'type': 'invalid_request_error', 'code': 'model_not_found'}}))
        self.assertIn(message, text)
        self.assertIn('model_not_found', text)
        self.assertIn('404', text)

    def test_plain_error_preserves_end_and_redacts_api_key(self):
        body = 'Fallo del servicio ' * 20 + 'private-test-key FIN'
        text = self.error_text(body)
        self.assertTrue(text.endswith('FIN'))
        self.assertNotIn('private-test-key', text)


if __name__ == '__main__':
    unittest.main()
