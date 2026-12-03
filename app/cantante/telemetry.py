"""Structured session telemetry for Cantante.

Design rules (observability-and-instrumentation):

- Log events, not prose: every record is a JSON object with a stable event name.
- Correlation: every record carries the session id created at startup.
- Never raise: telemetry must never take down the application.
- Never log secrets: values are redacted and length-bounded.
- Outside an active session (tests, imports) the helpers only update bounded
  in-memory counters, so there is no filesystem side effect.
"""
from __future__ import annotations

from collections import deque
from pathlib import Path
import json
import re
import threading
import time

# Fields whose values must never be recorded, whatever their content.
_SENSITIVE_FIELDS = frozenset({
    'api_key', 'apikey', 'key', 'token', 'password', 'secret', 'credential',
})

_MAX_TEXT = 500
_MAX_EVENTS_PER_SERIES = 5_000
_LATENCY_WINDOW = 200

_STATE: dict = {
    'session_id': None,
    'entry_point': None,
    'stream': None,
    'counters': {},
    'latencies_ms': deque(maxlen=_LATENCY_WINDOW),
    'error_events': deque(maxlen=50),
}
_LOCK = threading.Lock()


def _redact(value: str) -> str:
    """Remove anything that looks like a credential before writing a record."""
    value = re.sub(r'AIza[\w-]+', '[clave oculta]', value)
    value = re.sub(r'(?i)([?&]key=)[^&\s]+', r'\1[oculta]', value)
    value = re.sub(r'[\w-]{40,}', '[secreto oculto]', value)
    return value[:_MAX_TEXT]


def _clean_fields(fields: dict) -> dict:
    clean = {}
    for name, value in fields.items():
        if name.lower() in _SENSITIVE_FIELDS:
            clean[name] = '[oculto]'
            continue
        if value is None or isinstance(value, (bool, int, float)):
            clean[name] = value
        elif isinstance(value, str):
            clean[name] = _redact(value)
        else:
            clean[name] = _redact(str(value))
    return clean


def start_session(root, entry_point: str = 'app') -> str:
    """Open the session log under ``root`` and return the session id."""
    with _LOCK:
        close_session()
        session_id = time.strftime('%Y%m%d-%H%M%S') + '-' + threading.get_ident() % 100000
        _STATE['session_id'] = session_id
        _STATE['entry_point'] = entry_point
        _STATE['counters'].clear()
        _STATE['latencies_ms'].clear()
        _STATE['error_events'].clear()
        stream = None
        try:
            log_dir = Path(root) / 'runtime'
            log_dir.mkdir(parents=True, exist_ok=True)
            stream = (log_dir / 'session-events.jsonl').open('a', encoding='utf-8')
        except OSError:
            stream = None
        _STATE['stream'] = stream
        session, point = session_id, entry_point
    event('session_started', entry_point=point)
    return session


def event(name: str, **fields) -> None:
    """Record one structured event. Never raises; outside a session it just counts."""
    with _LOCK:
        counters = _STATE['counters']
        counters[name] = counters.get(name, 0) + 1
        stream, session_id = _STATE['stream'], _STATE['session_id']
        record = None if stream is None else {
            'ts': round(time.time(), 3),
            'session': session_id,
            'event': name,
            **_clean_fields(fields),
        }
    if record is None:
        return
    try:
        stream.write(json.dumps(record, ensure_ascii=False) + '\n')
        stream.flush()
    except (OSError, ValueError):
        pass


def observe_latency(name: str, milliseconds: float) -> None:
    """Keep a bounded latency sample for a named operation (percentiles, never mean)."""
    with _LOCK:
        _STATE['latencies_ms'].append((name, float(milliseconds)))
        _STATE['counters'][name + '.samples'] = _STATE['counters'].get(name + '.samples', 0) + 1


def error_event(name: str, error: BaseException | str, **fields) -> None:
    """Record a failure with its reason; keeps a bounded copy for the UI."""
    reason = _redact(str(error))
    with _LOCK:
        _STATE['error_events'].append({'event': name, 'reason': reason})
    event(name, error_reason=reason, severity='error', **fields)


def snapshot() -> dict:
    """Aggregate view for the operator: counts plus latency percentiles."""
    with _LOCK:
        samples = list(_STATE['latencies_ms'])
        counters = dict(_STATE['counters'])
        errors = list(_STATE['error_events'])
    latency = {}
    for name in {sample[0] for sample in samples}:
        values = sorted(value for measured, value in samples if measured == name)
        if values:
            latency[name] = {
                'count': len(values),
                'p50': round(values[len(values) // 2], 1),
                'p95': round(values[min(len(values) - 1, int(len(values) * 0.95))], 1),
                'max': round(values[-1], 1),
            }
    return {
        'session': _STATE.get('session_id'),
        'entry_point': _STATE.get('entry_point'),
        'counters': counters,
        'latency_ms': latency,
        'recent_errors': errors[-10:],
    }


def close_session() -> None:
    with _LOCK:
        stream, _STATE['stream'] = _STATE['stream'], None
        _STATE['session_id'] = None
        _STATE['entry_point'] = None
    if stream is not None:
        try:
            stream.close()
        except OSError:
            pass