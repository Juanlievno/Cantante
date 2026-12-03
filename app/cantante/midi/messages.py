"""Small, pygame-independent representation of useful MIDI messages."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class MidiMessage:
    """A Note, Controller, or Program Change received from a named input."""

    port: str
    type: str
    channel: int
    number: int
    value: int

    def same_control(self, other: "MidiMessage") -> bool:
        """Whether two messages came from the same physical control.

        Values are deliberately excluded: a note release and press belong to the
        same mapped control.
        """
        return (self.port, self.type, self.channel, self.number) == (
            other.port,
            other.type,
            other.channel,
            other.number,
        )
