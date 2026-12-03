"""Puntual: la telemetría misma. Redacción, formato y aislamiento de sesión."""
import json
import tempfile
import unittest
from pathlib import Path

from cantante import telemetry


class TelemetryTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory(prefix='cantante-telemetry-')
        self.root = Path(self.folder.name)
        telemetry.close_session()

    def tearDown(self):
        telemetry.close_session()
        self.folder.cleanup()

    def _log_path(self):
        return self.root / 'runtime' / 'session-events.jsonl'

    def test_records_are_structured_json_with_correlation_id(self):
        session = telemetry.start_session(self.root, entry_point='test')
        telemetry.event('app_started', build='linux')
        telemetry.close_session()
        lines = self._log_path().read_text(encoding='utf-8').splitlines()
        self.assertEqual(len(lines), 2)  # session_started + app_started
        for line in lines:
            record = json.loads(line)
            self.assertEqual(record['session'], session)
            self.assertIn('ts', record)
            self.assertIn('event', record)
        self.assertEqual(json.loads(lines[1])['event'], 'app_started')

    def test_secrets_are_redacted_and_field_names_blocked(self):
        telemetry.start_session(self.root, entry_point='test')
        secret = 'clave-ficticia-de-prueba-abcdefghijklmnopqrstuvwxyz'
        telemetry.event('voice_error',
                        api_key=secret,
                        error_reason=f'fallo con clave {secret} y ?key={secret}')
        telemetry.close_session()
        content = self._log_path().read_text(encoding='utf-8')
        self.assertNotIn(secret, content)
        record = json.loads(content.splitlines()[-1])
        self.assertEqual(record['api_key'], '[oculto]')
        self.assertIn('[secreto oculto]', record['error_reason'])
        self.assertIn('key=[oculta]', record['error_reason'])

    def test_snapshot_reports_counts_and_latency_percentiles(self):
        telemetry.start_session(self.root, entry_point='test')
        for _ in range(3):
            telemetry.event('mode_changed', mode_from='face', mode_to='show')
        for value in (10.0, 20.0, 30.0, 40.0, 100.0):
            telemetry.observe_latency('voice_turn', value)
        view = telemetry.snapshot()
        self.assertEqual(view['counters']['mode_changed'], 3)
        latency = view['latency_ms']['voice_turn']
        self.assertEqual(latency['count'], 5)
        self.assertEqual(latency['p50'], 20.0)
        self.assertEqual(latency['max'], 100.0)
        self.assertIn('p95', latency)

    def test_events_without_session_stay_in_memory_and_write_nothing(self):
        before = self._log_path().exists()
        telemetry.event('mode_changed', mode_from='face', mode_to='conversation')
        telemetry.observe_latency('voice_turn', 12.0)
        view = telemetry.snapshot()
        self.assertFalse(self._log_path().exists())
        self.assertFalse(before)
        self.assertIsNone(view['session'])
        self.assertEqual(view['counters'].get('mode_changed'), 1)

    def test_telemetry_never_raises_on_undecodable_fields(self):
        telemetry.start_session(self.root, entry_point='test')
        telemetry.event('odd_event',
                        weird={'no': 'serializable directo'},
                        device=None,
                        retries=2,
                        flag=True,
                        ratio=0.5)
        telemetry.close_session()
        record = json.loads(self._log_path().read_text(encoding='utf-8').splitlines()[-1])
        self.assertIn('weird', record)
        self.assertEqual(record['device'], None)
        self.assertEqual(record['retries'], 2)
        self.assertTrue(record['flag'])
        self.assertEqual(record['ratio'], 0.5)


if __name__ == '__main__':
    unittest.main()