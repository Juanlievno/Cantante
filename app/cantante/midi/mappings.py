"""Persisted user-defined MIDI mappings and their trigger semantics."""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
import json
from pathlib import Path
from typing import Iterable

from .messages import MidiMessage


VALID_BEHAVIORS = frozenset(("momentary", "fixed", "one-shot", "toggle", "paired"))


@dataclass(frozen=True)
class MidiMapping:
    action: str
    behavior: str
    message: MidiMessage
    release_message: MidiMessage | None = None
    match_value: bool = False

    def __post_init__(self) -> None:
        if self.behavior not in VALID_BEHAVIORS:
            raise ValueError(f"unknown MIDI behavior: {self.behavior}")
        if type(self.match_value) is not bool:
            raise ValueError("match_value must be boolean")
        if self.behavior == 'paired':
            if self.release_message is None:
                raise ValueError('paired mapping needs a release message')
            if _matches(self.message, self.release_message, True):
                raise ValueError('activation and release messages must differ')


class MappingStore:
    """Mapping collection with atomic, corruption-tolerant JSON persistence."""

    def __init__(self, mappings: Iterable[MidiMapping] = ()) -> None:
        self._mappings = tuple(mappings)
        self._held_one_shots: set[tuple[str, str, int, int]] = set()
        self._toggled: set[str] = set()

    def reset_triggers(self, *, keep_actions=()):
        self._held_one_shots.clear()
        self._toggled.intersection_update(keep_actions)

    @property
    def mappings(self) -> tuple[MidiMapping, ...]:
        return self._mappings

    @classmethod
    def load(cls, path: Path) -> "MappingStore":
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict) or not isinstance(raw.get("mappings"), list):
                raise ValueError("mapping file must contain mappings")
            mappings = tuple(_mapping_from_json(item) for item in raw["mappings"])
        except FileNotFoundError:
            return cls()
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError, KeyError):
            _quarantine(path)
            return cls()
        return cls(mappings)

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(path.name + ".tmp")
        payload = {"mappings": [asdict(mapping) for mapping in self._mappings]}
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        temporary.replace(path)

    def assign(self, mapping: MidiMapping, *, replace: bool = False) -> bool:
        """Assign a control, refusing duplicate controls until confirmed.

        Returns ``False`` when replacement confirmation is required.
        """
        duplicates = [
            existing for existing in self._mappings if _overlap(existing, mapping)
        ]
        conflicting = [existing for existing in duplicates if existing.action != mapping.action]
        if conflicting and not replace:
            return False
        kept = tuple(
            existing
            for existing in self._mappings
            if existing not in duplicates and existing.action != mapping.action
        )
        self._mappings = kept + (mapping,)
        self._toggled.intersection_update(item.action for item in self._mappings)
        return True

    def delete(self, action: str) -> bool:
        before = len(self._mappings)
        self._mappings = tuple(item for item in self._mappings if item.action != action)
        self._toggled.discard(action)
        return len(self._mappings) != before

    def retarget_port(self, old_port: str, new_port: str) -> None:
        """Move mappings from one selected MIDI input to another.

        Cantante opens only one MIDI input at a time, so mappings learned on
        the previous selected port should continue working after the user
        explicitly changes that port in Configuración.
        """
        if old_port == new_port:
            return
        def move(message):
            return replace(message, port=new_port) if message and message.port == old_port else message
        self._mappings = tuple(replace(item, message=move(item.message),
                                      release_message=move(item.release_message))
                               for item in self._mappings)
        self.reset_triggers()

    def mapping_for(self, action: str) -> MidiMapping | None:
        return next((item for item in self._mappings if item.action == action), None)

    def dispatch(self, message: MidiMessage, *, ignore_channel: bool = False) -> tuple[tuple[str, bool], ...]:
        """Return action/pressed events for one incoming message.

        Momentary emits press/release. Fixed and one-shot activate; toggle
        alternates; paired matches separately learned activation and release.
        Legacy mappings retain their non-zero/zero CC semantics. New exact
        mappings distinguish CC values and Note On/Off, including zero.
        """
        key = (message.port, message.type, -1 if ignore_channel else message.channel, message.number)
        # Program Change has no release byte: program 0 is still a press.
        pressed = message.type == "program" or message.value != 0
        events: list[tuple[str, bool]] = []
        for mapping in self._mappings:
            if mapping.behavior == 'paired':
                if _matches(mapping.release_message, message, True, ignore_channel):
                    events.append((mapping.action, False))
                elif _matches(mapping.message, message, True, ignore_channel):
                    events.append((mapping.action, True))
                continue
            # A Note Off rearms a Note On trigger even though its value differs.
            if not pressed:
                self._held_one_shots.discard(key)
            same = _matches(mapping.message, message, mapping.match_value, ignore_channel)
            if not same:
                continue
            if mapping.behavior == "momentary":
                events.append((mapping.action, pressed))
            elif mapping.behavior == "fixed" and (pressed or mapping.match_value):
                events.append((mapping.action, True))
            elif mapping.behavior in ("one-shot", "toggle"):
                # PC and an explicitly learned CC value are complete events.
                instant = message.type == 'program' or (mapping.match_value and
                          (message.type == 'cc' or not message.value))
                fire = instant or (pressed and key not in self._held_one_shots)
                if not instant and fire:
                    self._held_one_shots.add(key)
                if fire:
                    active = True
                    if mapping.behavior == 'toggle':
                        active = mapping.action not in self._toggled
                        self._toggled.symmetric_difference_update((mapping.action,))
                    events.append((mapping.action, active))
        return tuple(events)


def _matches(expected, received, match_value=False, ignore_channel=False):
    if expected is None:
        return False
    same = (expected.port, expected.type, expected.number) == (received.port, received.type, received.number)
    if not same or (not ignore_channel and expected.channel != received.channel):
        return False
    if not match_value or expected.type == 'program':
        return True
    if expected.type == 'note':
        return bool(expected.value) == bool(received.value)
    return expected.value == received.value


def _overlap(first, second):
    for a in (first.message, first.release_message):
        for b in (second.message, second.release_message):
            if a is not None and b is not None and _matches(a, b,
                    (first.match_value or first.behavior == 'paired') and
                    (second.match_value or second.behavior == 'paired')):
                return True
    return False


def _message_from_json(message):
    if not isinstance(message, dict):
        raise ValueError('mapping message must be an object')
    fields = ('port', 'type', 'channel', 'number', 'value')
    if not isinstance(message.get('port'), str) or not isinstance(message.get('type'), str):
        raise ValueError('MIDI port and type must be strings')
    if any(type(message.get(field)) is not int for field in fields[2:]):
        raise ValueError('MIDI channel, number, and value must be integers')
    return MidiMessage(**{field: message[field] for field in fields})


def _mapping_from_json(value: object) -> MidiMapping:
    if not isinstance(value, dict):
        raise ValueError("mapping must be an object")
    message = _message_from_json(value.get('message'))
    action = value.get("action")
    behavior = value.get("behavior")
    if not isinstance(action, str) or not isinstance(behavior, str):
        raise ValueError("mapping action and behavior must be strings")
    release = value.get('release_message')
    return MidiMapping(action, behavior, message,
                       _message_from_json(release) if release is not None else None,
                       value.get('match_value', False))


def _quarantine(path: Path) -> None:
    if not path.exists():
        return
    invalid = path.with_suffix(path.suffix + ".invalid")
    try:
        path.replace(invalid)
    except OSError:
        pass


def default_v02_mappings(port: str, channel: int = 15) -> tuple[MidiMapping, ...]:
    """Recommended DAW mapping on MIDI channel 16 (zero-based 15)."""
    specs = (
        ("set_mode_face", "fixed", "program", 0),
        ("set_mode_quiet", "fixed", "program", 1),
        ("set_mode_conversation", "fixed", "program", 2),
        ("set_mode_show", "fixed", "program", 3),
        ("conversation_push_to_talk", "momentary", "note", 36),
        ("eyes_closed", "momentary", "note", 37),
        ("eyes_left", "momentary", "note", 38),
        ("eyes_right", "momentary", "note", 39),
        ("eyes_center", "momentary", "note", 40),
        ("mouth_closed", "momentary", "note", 41),
        ("mouth_open_1", "momentary", "note", 42),
        ("mouth_open_full", "momentary", "note", 43),
    )
    return tuple(MidiMapping(action, behavior, MidiMessage(port, kind, channel, number, 127))
                 for action, behavior, kind, number in specs)

def mapping_action_event(action: str, pressed: bool):
    """Convert persisted mapping names to the input-agnostic action catalogue."""
    from cantante.control.actions import Action, ActionEvent
    if action == "conversation_push_to_talk":
        return ActionEvent(Action.PTT_START if pressed else Action.PTT_STOP, True)
    try:
        return ActionEvent(Action(action), pressed)
    except ValueError:
        return None


def default_v031_mappings(port: str, channel: int = 15) -> tuple[MidiMapping, ...]:
    """V0.3.1 defaults: FACE/CONVERSATION/SHOW only; QUIET stays legacy-internal."""
    specs = (
        ("set_mode_face", "fixed", "program", 0),
        ("set_mode_conversation", "fixed", "program", 2),
        ("set_mode_show", "fixed", "program", 3),
        ("conversation_push_to_talk", "momentary", "note", 36),
        ("eyes_closed", "momentary", "note", 37),
        ("eyes_left", "momentary", "note", 38),
        ("eyes_right", "momentary", "note", 39),
        ("eyes_center", "momentary", "note", 40),
        ("mouth_closed", "momentary", "note", 41),
        ("mouth_open_1", "momentary", "note", 42),
        ("mouth_open_full", "momentary", "note", 43),
    )
    return tuple(MidiMapping(action, behavior, MidiMessage(port, kind, channel, number, 127))
                 for action, behavior, kind, number in specs)
