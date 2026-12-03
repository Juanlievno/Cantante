"""Windows PortAudio backend used by Cantante V0.3.

The module keeps ``sounddevice`` behind a small boundary so the rest of the
application remains platform agnostic and tests can inject a fake backend.
"""
from __future__ import annotations

from pathlib import Path
import math
import time
import wave
from typing import Any

import numpy as np

from cantante.errors import AudioBusyError, ComponentMissingError, ComponentUnavailableError
from .audio_types import AudioDeviceInfo, ChannelMode
from .channels import selected_channels


def _load_sounddevice():
    try:
        import sounddevice as sd
    except ImportError as error:
        raise ComponentMissingError("sounddevice") from error
    return sd


def resample_mono(samples: np.ndarray, source_rate: float, target_rate: int = 16000) -> np.ndarray:
    """Linearly resample one mono float32 stream without another dependency."""
    data=np.asarray(samples,dtype=np.float32).reshape(-1)
    if data.size == 0 or int(round(source_rate)) == target_rate:
        return data.copy()
    target_length=max(1,int(round(data.size*target_rate/float(source_rate))))
    old=np.linspace(0.0,1.0,num=data.size,endpoint=False)
    new=np.linspace(0.0,1.0,num=target_length,endpoint=False)
    return np.interp(new,old,data).astype(np.float32)


def _to_mono(block: np.ndarray, mode: ChannelMode) -> np.ndarray:
    data=np.asarray(block,dtype=np.float32)
    if data.ndim == 1:
        data=data[:,None]
    if data.shape[1] < 1:
        raise ValueError("audio input has no channels")
    indices = selected_channels(mode, data.shape[1])
    return data[:, indices].mean(axis=1, dtype=np.float32)


def _pcm16(samples: np.ndarray) -> bytes:
    clipped=np.clip(np.asarray(samples,dtype=np.float32),-1.0,1.0)
    return (clipped*32767.0).astype('<i2').tobytes()


class WindowsAudioBackend:
    def __init__(self, *, sd: Any | None = None) -> None:
        self.sd=sd if sd is not None else _load_sounddevice()

    def list_devices(self) -> tuple[AudioDeviceInfo,...]:
        try:
            raw=self.sd.query_devices()
        except Exception as error:
            raise ComponentUnavailableError("Windows audio devices") from error
        result=[]
        for index,item in enumerate(raw):
            result.append(AudioDeviceInfo(
                str(index),str(item.get('name',f'Device {index}')),
                int(item.get('max_input_channels',0)),int(item.get('max_output_channels',0)),
                float(item.get('default_samplerate',44100.0) or 44100.0),
            ))
        return tuple(result)

    def device(self, device_id: str, *, input: bool = False, output: bool = False) -> AudioDeviceInfo:
        devices=self.list_devices()
        candidates=devices
        if device_id != 'default':
            candidates=tuple(d for d in devices if d.id==str(device_id))
        else:
            default_index=None
            try:
                default_pair=self.sd.default.device
                if input: default_index=int(default_pair[0])
                elif output: default_index=int(default_pair[1])
                if default_index is not None and default_index>=0:
                    candidates=tuple(d for d in devices if d.id==str(default_index))
                else:
                    candidates=()
            except Exception:
                candidates=()

        if not candidates:
            raise ComponentUnavailableError(f"audio device: {device_id}")
        device=candidates[0]
        if input and not device.is_input: raise ComponentUnavailableError(f"audio input: {device.name}")
        if output and not device.is_output: raise ComponentUnavailableError(f"audio output: {device.name}")
        return device

    def validate_input(self, device_id: str, mode: ChannelMode, *, available_channels: int | None = None) -> AudioDeviceInfo:
        device=self.device(device_id,input=True)
        channels=device.max_input_channels if available_channels is None else int(available_channels)
        selected_channels(mode,channels)
        return device

    def recorder(self, device_id: str, channel_mode: ChannelMode) -> 'WindowsCapture':
        return WindowsCapture(self,device_id,channel_mode)

    def level_input(self, device_id: str, channel_mode: ChannelMode) -> 'WindowsLevelInput':
        return WindowsLevelInput(self,device_id,channel_mode)

    def playback(self, device_id: str) -> 'WindowsPlayback':
        return WindowsPlayback(self,device_id)


class WindowsCapture:
    """PTT recorder matching the existing AlsaCapture start/stop contract."""
    def __init__(self, backend: WindowsAudioBackend, device_id: str, channel_mode: ChannelMode) -> None:
        self.backend=backend; self.device_id=device_id; self.channel_mode=channel_mode
        self._stream=None; self._blocks:list[np.ndarray]=[]; self._output:Path|None=None; self._rate=16000.0

    def start(self, output: Path) -> None:
        if self._stream is not None: raise AudioBusyError("audio capture is already active")
        device=self.backend.validate_input(self.device_id,self.channel_mode)
        channels=max(selected_channels(self.channel_mode,device.max_input_channels))+1
        self._blocks=[]; self._output=Path(output); self._output.parent.mkdir(parents=True,exist_ok=True)
        self._rate=float(device.default_samplerate or 48000.0)
        index=None if self.device_id=='default' else int(device.id)
        def callback(indata,frames,time_info,status):
            self._blocks.append(_to_mono(np.asarray(indata),self.channel_mode))
        try:
            self._stream=self.backend.sd.InputStream(device=index,samplerate=self._rate,channels=channels,dtype='float32',callback=callback)
            self._stream.start()
        except Exception as error:
            if self._stream is not None:
                try: self._stream.close()
                except Exception: pass
            self._stream=None; self._output=None
            raise ComponentUnavailableError(f"audio capture: {device.name}: {error}") from error

    def stop(self, timeout_s: float = 2.0) -> Path:
        if self._stream is None or self._output is None: raise AudioBusyError("audio capture is not active")
        stream=self._stream; output=self._output
        self._stream=None; self._output=None
        try:
            stream.stop(); stream.close()
        except Exception as error:
            raise ComponentUnavailableError("audio capture stop") from error
        if not self._blocks: raise ComponentUnavailableError("micrófono: no se grabó audio")
        mono=np.concatenate(self._blocks)
        mono=resample_mono(mono,self._rate,16000)
        if mono.size < 160: raise ComponentUnavailableError("micrófono: no se grabó audio")
        with wave.open(str(output),'wb') as wav:
            wav.setnchannels(1); wav.setsampwidth(2); wav.setframerate(16000); wav.writeframes(_pcm16(mono))
        return output

    def close(self) -> None:
        if self._stream is not None:
            try: self._stream.stop(); self._stream.close()
            finally: self._stream=None; self._output=None; self._blocks=[]


class WindowsLevelInput:
    def __init__(self, backend: WindowsAudioBackend, device_id: str, channel_mode: ChannelMode) -> None:
        self.backend=backend; self.device_id=device_id; self.channel_mode=channel_mode
        self._stream=None; self._level=0.0; self.error: str|None=None

    def start(self) -> None:
        if self._stream is not None: raise AudioBusyError("SHOW input is already active")
        device=self.backend.validate_input(self.device_id,self.channel_mode)
        channels=max(selected_channels(self.channel_mode,device.max_input_channels))+1
        index=None if self.device_id=='default' else int(device.id)
        rate=float(device.default_samplerate or 48000.0)
        def callback(indata,frames,time_info,status):
            try:
                mono=_to_mono(np.asarray(indata),self.channel_mode)
                level=float(math.sqrt(float(np.mean(mono*mono)))) if mono.size else 0.0
                self._level=self._level*0.65+min(1.0,max(0.0,level))*0.35
            except Exception as exc:
                self.error=str(exc)
        try:
            self._stream=self.backend.sd.InputStream(device=index,samplerate=rate,channels=channels,dtype='float32',callback=callback)
            self._stream.start()
        except Exception as error:
            if self._stream is not None:
                try: self._stream.close()
                except Exception: pass
            self._stream=None
            raise ComponentUnavailableError(f"SHOW input: {device.name}: {error}") from error

    def stop(self) -> None:
        if self._stream is None: return
        stream=self._stream; self._stream=None
        try: stream.stop(); stream.close()
        finally: self._level=0.0

    def level(self) -> float: return float(self._level)


class WindowsPlayback:
    def __init__(self, backend: WindowsAudioBackend, device_id: str, *, monotonic=time.monotonic) -> None:
        self.backend=backend; self.device_id=device_id; self._monotonic=monotonic; self._started=False; self._started_at=0.0

    def start(self, path: Path) -> None:
        self.stop(); device=self.backend.device(self.device_id,output=True)
        try:
            with wave.open(str(path),'rb') as wav:
                rate=wav.getframerate(); channels=wav.getnchannels(); width=wav.getsampwidth(); frames=wav.readframes(wav.getnframes())
            if width!=2: raise ValueError("voice output requires 16-bit WAV")
            data=np.frombuffer(frames,dtype='<i2').astype(np.float32)/32768.0
            if channels>1: data=data.reshape(-1,channels)
            index=None if self.device_id=='default' else int(device.id)
            try:
                self.backend.sd.check_output_settings(device=index,samplerate=rate,channels=channels,dtype='float32')
            except Exception:
                # WASAPI shared endpoints may only accept their current mix rate.
                target_rate=int(round(device.default_samplerate))
                self.backend.sd.check_output_settings(device=index,samplerate=target_rate,channels=channels,dtype='float32')
                if channels==1:
                    data=resample_mono(data,rate,target_rate)
                else:
                    data=np.column_stack([resample_mono(data[:,channel],rate,target_rate) for channel in range(channels)])
                rate=target_rate
            self.backend.sd.play(data,rate,device=index,blocking=False)
        except Exception as error:
            raise ComponentUnavailableError(f"voice output: {device.name}: {error}") from error
        self._started_at=self._monotonic(); self._started=True

    def stop(self) -> None:
        if self._started:
            try: self.backend.sd.stop()
            except Exception: pass
        self._started=False

    def is_playing(self) -> bool:
        if not self._started: return False
        try:
            stream=self.backend.sd.get_stream()
            active=bool(getattr(stream,'active',False))
        except Exception:
            active=False
        if not active: self._started=False
        return active

    def position_ms(self) -> int:
        return 0 if not self._started else max(0,int((self._monotonic()-self._started_at)*1000))
