from __future__ import annotations
from dataclasses import dataclass
from enum import Enum

class ChannelMode(str, Enum):
    MONO='mono'
    LEFT='left'
    RIGHT='right'
    MIX='mix'

@dataclass(frozen=True)
class AudioDeviceInfo:
    id: str
    name: str
    max_input_channels: int
    max_output_channels: int
    default_samplerate: float

    @property
    def is_input(self)->bool: return self.max_input_channels>0
    @property
    def is_output(self)->bool: return self.max_output_channels>0
