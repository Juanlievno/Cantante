"""The only module which talks to :mod:`pygame.midi`."""

from __future__ import annotations

from dataclasses import dataclass
import locale
import sys
from typing import Any

from .messages import MidiMessage


@dataclass(frozen=True)
class MidiInputPortInfo:
    """One concrete MIDI input exposed by PortMidi/pygame.

    ``selector`` is deliberately separate from the human label and from the
    message ``port`` name.  This lets Cantante choose between duplicate device
    names without breaking the mapping format used by older releases.
    """

    index: int
    interface: str
    name: str
    opened: bool
    ordinal: int = 0

    @property
    def selector(self) -> str:
        return f"midi:{self.interface}¦{self.name}¦{self.ordinal}"

    @property
    def message_port(self) -> str:
        return self.name or f"MIDI #{self.index}"

    @property
    def label(self) -> str:
        name = self.name or "SIN NOMBRE"
        interface = self.interface or "MIDI"
        state = " / ABIERTO" if self.opened else ""
        return f"{name} [{interface} / ID {self.index}{state}]"


class MidiService:
    """Read a deliberately selected MIDI input without affecting keyboard use."""

    def __init__(self, selected_port: str | None = None, midi: Any | None = None) -> None:
        if midi is None:
            try:
                if sys.platform == 'win32':
                    from .windows_inventory import WindowsMidi
                    midi_module = WindowsMidi()
                else:
                    import pygame.midi as midi_module
            except ImportError:
                midi_module = None
            midi = midi_module
        self._midi = midi
        self._input: Any | None = None
        self._port: str | None = None
        self._selector: str | None = None
        self._ports: tuple[str, ...] = ()
        self._input_ports: tuple[MidiInputPortInfo, ...] = ()
        self._error: str = ""
        if midi is not None:
            self._open(selected_port)

    @property
    def ports(self) -> tuple[str, ...]:
        """Legacy list of message-port names kept for V0.3.2 compatibility."""
        return self._ports

    @property
    def input_ports(self) -> tuple[MidiInputPortInfo, ...]:
        return self._input_ports

    @property
    def selectors(self) -> tuple[str, ...]:
        return tuple(port.selector for port in self._input_ports)

    @property
    def port_labels(self) -> dict[str, str]:
        return {port.selector: port.label for port in self._input_ports}

    @property
    def port(self) -> str | None:
        """Name carried by decoded messages and existing mapping files."""
        return self._port

    @property
    def selector(self) -> str | None:
        """Exact selected OS input, suitable for UserSettings persistence."""
        return self._selector

    @property
    def selected_label(self) -> str | None:
        selected = next((p for p in self._input_ports if p.selector == self._selector), None)
        return selected.label if selected else None

    @property
    def error(self) -> str:
        return self._error

    @property
    def is_open(self) -> bool:
        return self._input is not None

    def poll(self) -> list[MidiMessage]:
        if self._input is None:
            return []
        if hasattr(self._input, "poll") and not self._input.poll():
            return []
        result: list[MidiMessage] = []
        for raw, _timestamp in self._input.read(32):
            message = self._decode(raw)
            if message is not None:
                result.append(message)
        return result

    def _close_input(self) -> None:
        if self._input is not None:
            stream = self._input
            self._input = None
            stream.close()

    def close(self) -> None:
        self._close_input()
        if self._midi is not None and hasattr(self._midi, "quit"):
            self._midi.quit()

    def refresh(self, selected_port: str | None = None) -> None:
        """Discard PortMidi's cached inventory before discovering current devices.

        Close our input first, and resolve the selector against the new inventory;
        a device index from the previous enumeration is no longer reliable.
        Selection alone does not reinitialize PortMidi.
        """
        if self._midi is not None and hasattr(self._midi, 'refresh_inventory'):
            self._error = ''
            self._midi.refresh_inventory()
            self._open('__none__')
            if self.is_open and self._selector == selected_port and selected_port in self.selectors:
                return
            self._close_input()
            self._port = self._selector = None
            self._open(selected_port)
            return
        self._close_input()
        self._port = None
        self._selector = None
        self._ports = ()
        self._input_ports = ()
        self._error = ""
        if self._midi is not None:
            self._midi.quit()
            self._open(selected_port)

    def select_port(self, selected_port: str | None) -> None:
        """Open one already-discovered OS MIDI input in the current runtime.

        The raw Windows probe succeeds when PortMidi stays initialized from
        discovery through ``Input(device_id)``.  Do the same here instead of
        quitting/reinitializing the subsystem between picker selection and open.
        """
        self._error = ""
        if self._midi is None or selected_port is None:
            self._close_input()
            self._port = self._selector = None
            return
        chosen = next((port for port in self._input_ports if port.selector == selected_port), None)
        if chosen is None:
            chosen = next(
                (port for port in self._input_ports if port.message_port == selected_port or port.name == selected_port),
                None,
            )
        if chosen is None:
            self._close_input()
            self._port = self._selector = None
            self._error = f"PUERTO MIDI NO DISPONIBLE: {selected_port}"
            return
        if self.is_open and self._selector == chosen.selector:
            return
        self._close_input()
        self._port = None
        self._selector = chosen.selector
        try:
            self._input = self._midi.Input(chosen.index)
            self._port = chosen.message_port
        except Exception as exc:
            self._input = None
            self._port = None
            self._error = f"NO SE PUDO ABRIR MIDI {chosen.label}: {exc}"

    def retry_selected_port(self) -> None:
        """Retry the exact input retained after a transient open failure."""
        selected_port = self._selector
        if selected_port is not None:
            self.select_port(selected_port)

    def _open(self, selected_port: str | None) -> None:
        assert self._midi is not None
        try:
            self._midi.init()
            occurrences: dict[tuple[str, str], int] = {}
            inputs: list[MidiInputPortInfo] = []
            for index in range(self._midi.get_count()):
                info = self._midi.get_device_info(index)
                if not info or not bool(info[2]):
                    continue
                interface = _text(info[0]).strip()
                name = _text(info[1]).strip()
                key = (interface, name)
                ordinal = occurrences.get(key, 0)
                occurrences[key] = ordinal + 1
                inputs.append(
                    MidiInputPortInfo(
                        index=index,
                        interface=interface,
                        name=name,
                        opened=bool(info[4]) if len(info) > 4 else False,
                        ordinal=ordinal,
                    )
                )
        except Exception as exc:
            self._error = f"ENUMERACIÓN MIDI: {exc}"
            return

        self._input_ports = tuple(inputs)
        self._ports = tuple(port.message_port for port in inputs)
        chosen: MidiInputPortInfo | None = None
        if selected_port is not None:
            chosen = next((port for port in inputs if port.selector == selected_port), None)
            if chosen is None:
                # Backward compatibility: old settings stored only pygame's
                # device name.  Open the first match and let V0.3.4 migrate the
                # persisted setting to the exact selector.
                chosen = next(
                    (port for port in inputs if port.message_port == selected_port or port.name == selected_port),
                    None,
                )
        elif len(inputs) == 1:
            chosen = inputs[0]
        if chosen is None:
            return
        self.select_port(chosen.selector)

    def _decode(self, raw: Any) -> MidiMessage | None:
        if self._port is None or not raw:
            return None
        status, number, value = (int(raw[0]), int(raw[1]), int(raw[2]))
        message_type = status & 0xF0
        if message_type in (0x80, 0x90):
            # Note Off may carry a non-zero release velocity.  Cantante maps
            # note value to press/release semantics, so normalize every real
            # Note Off to zero while preserving Note On velocity.
            note_value = 0 if message_type == 0x80 else value
            return MidiMessage(self._port, "note", status & 0x0F, number, note_value)
        if message_type == 0xB0:
            return MidiMessage(self._port, "cc", status & 0x0F, number, value)
        if message_type == 0xC0:
            return MidiMessage(self._port, "program", status & 0x0F, number, number)
        return None


def _text(value: Any) -> str:
    if not isinstance(value, bytes):
        return str(value)
    try:
        return value.decode("utf-8")
    except UnicodeDecodeError:
        # PortMidi/WinMM may return names in the active Windows ANSI code page.
        # cp1252 is the common fallback and preserves punctuation that UTF-8
        # replacement decoding would collapse into indistinguishable � chars.
        encoding = locale.getpreferredencoding(False) or "cp1252"
        for candidate in (encoding, "cp1252", "latin-1"):
            try:
                return value.decode(candidate)
            except (LookupError, UnicodeDecodeError):
                continue
        return value.decode("latin-1")


def _port_name(info: Any) -> str:
    """Compatibility helper used by older tests/importers."""
    return _text(info[1])
