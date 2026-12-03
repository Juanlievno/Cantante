"""Format negotiation and failed-start recovery without hardware streams."""
import tempfile
import types
import unittest
import wave
from pathlib import Path

import numpy as np

from cantante.audio.audio_types import ChannelMode
from cantante.audio.windows_backend import WindowsAudioBackend
from cantante.errors import ComponentUnavailableError
from tests.audio.test_windows_backend import FakeSDRuntime


class FormatSD(FakeSDRuntime):
    default = types.SimpleNamespace(device=(0, 1))

    def __init__(self, accepted_rates=(48000,)):
        super().__init__()
        self.accepted_rates = accepted_rates

    def query_devices(self):
        devices = super().query_devices()
        devices[1]['default_samplerate'] = 48000
        return devices

    def check_output_settings(self, *, device, channels, dtype, samplerate):
        if samplerate not in self.accepted_rates:
            raise RuntimeError('Invalid sample rate -9997')
        if channels not in (1, 2) or dtype != 'float32':
            raise RuntimeError('Invalid format')

    def play(self, data, rate, device=None, blocking=False):
        self.check_output_settings(device=device, channels=1 if data.ndim == 1 else data.shape[1],
                                   dtype=str(data.dtype), samplerate=rate)
        super().play(data, rate, device, blocking)


def write_wav(path, samples, rate=22050):
    with wave.open(str(path), 'wb') as output:
        output.setnchannels(1 if samples.ndim == 1 else samples.shape[1])
        output.setsampwidth(2)
        output.setframerate(rate)
        output.writeframes(np.asarray(samples * 32767, dtype='<i2').tobytes())


class WindowsOutputFormatTests(unittest.TestCase):
    def test_selected_output_resamples_mono_and_stereo_preserving_duration_and_pitch(self):
        time = np.arange(22050) / 22050
        left = .25 * np.sin(2 * np.pi * 440 * time)
        right = .5 * np.sin(2 * np.pi * 880 * time)
        for source in (left, np.column_stack((left, right))):
            with self.subTest(channels=source.ndim), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / 'voice.wav'
                write_wav(path, source)
                sd = FormatSD()
                WindowsAudioBackend(sd=sd).playback('1').start(path)
                data, rate, device, _ = sd.play_calls[0]
                self.assertEqual((rate, len(data), device), (48000, 48000, 1))
                self.assertEqual(data.ndim, source.ndim)
                channels = data[:, None] if data.ndim == 1 else data
                for index, expected_pitch in enumerate((440, 880)[:channels.shape[1]]):
                    self.assertEqual(int(np.argmax(np.abs(np.fft.rfft(channels[:, index])))), expected_pitch)
                self.assertAlmostEqual(float(np.max(channels[:, 0])), .25, places=3)
                if channels.shape[1] == 2:
                    self.assertAlmostEqual(float(np.max(channels[:, 1])), .5, places=3)

    def test_supported_default_keeps_original_rate_and_samples(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'voice.wav'
            samples = np.array([0, .125, -.25, .5], dtype=np.float32)
            write_wav(path, samples)
            sd = FormatSD(accepted_rates=(22050, 48000))
            WindowsAudioBackend(sd=sd).playback('default').start(path)
            data, rate, device, _ = sd.play_calls[0]
            self.assertEqual((rate, len(data), device), (22050, 4, None))
            np.testing.assert_array_equal(data, np.array([0, 4095, -8191, 16383], dtype=np.float32) / 32768)

    def test_no_supported_format_exposes_driver_reason_without_playing(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'voice.wav'
            write_wav(path, np.zeros(220))
            sd = FormatSD(accepted_rates=())
            with self.assertRaisesRegex(ComponentUnavailableError, 'Invalid sample rate -9997'):
                WindowsAudioBackend(sd=sd).playback('1').start(path)
            self.assertEqual(sd.play_calls, [])

    def test_playback_failure_exposes_original_driver_reason(self):
        class BusySD(FormatSD):
            def play(self, *args, **kwargs):
                raise RuntimeError('Device unavailable -9985')
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'voice.wav'
            write_wav(path, np.zeros(220))
            with self.assertRaisesRegex(ComponentUnavailableError, 'Device unavailable -9985'):
                WindowsAudioBackend(sd=BusySD((22050,))).playback('1').start(path)


class InputSD(FakeSDRuntime):
    def __init__(self, *, mono=False, fail_start=False, fail_close=False):
        super().__init__()
        self.mono = mono
        self.fail_start = fail_start
        self.fail_close = fail_close
        self.closed = False
        self.requested_channels = None

    def query_devices(self):
        devices = super().query_devices()
        if self.mono:
            devices[0]['max_input_channels'] = 1
        return devices

    def InputStream(self, **kwargs):
        self.requested_channels = kwargs['channels']
        stream = super().InputStream(**kwargs)
        if self.fail_start:
            def start():
                raise RuntimeError('Device busy -9985')
            def close():
                self.closed = True
                if self.fail_close:
                    raise RuntimeError('Cleanup failure')
            stream.start = start
            stream.close = close
        return stream


class WindowsInputRecoveryTests(unittest.TestCase):
    def test_constructor_failure_preserves_reason_and_allows_retry_without_stream(self):
        class UnavailableSD(InputSD):
            unavailable = True
            def InputStream(self, **kwargs):
                if self.unavailable:
                    raise RuntimeError('Invalid device -9996')
                return super().InputStream(**kwargs)
        for kind in ('capture', 'level'):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as directory:
                sd = UnavailableSD()
                backend = WindowsAudioBackend(sd=sd)
                source = backend.recorder('0', ChannelMode.MIX) if kind == 'capture' else backend.level_input('0', ChannelMode.MIX)
                args = (Path(directory) / 'capture.wav',) if kind == 'capture' else ()
                with self.assertRaisesRegex(ComponentUnavailableError, 'Invalid device -9996'):
                    source.start(*args)
                self.assertIsNone(sd.last_stream)
                self.assertFalse(sd.closed)
                sd.unavailable = False
                source.start(*args)
                source.stop()

    def test_mix_accepts_mono_for_capture_and_level_meter(self):
        with tempfile.TemporaryDirectory() as directory:
            sd = InputSD(mono=True)
            backend = WindowsAudioBackend(sd=sd)
            capture = backend.recorder('0', ChannelMode.MIX)
            capture.start(Path(directory) / 'capture.wav')
            path = capture.stop()
            with wave.open(str(path), 'rb') as audio:
                self.assertEqual(audio.getnchannels(), 1)
                self.assertGreater(audio.getnframes(), 160)
            self.assertEqual(sd.requested_channels, 1)
            level = backend.level_input('0', ChannelMode.MIX)
            level.start()
            self.assertEqual(sd.requested_channels, 1)
            self.assertGreater(level.level(), 0)
            level.stop()

    def test_right_still_rejects_mono(self):
        with self.assertRaises(ValueError):
            WindowsAudioBackend(sd=InputSD(mono=True)).validate_input('0', ChannelMode.RIGHT)

    def test_failed_start_closes_capture_and_level_streams_and_allows_retry(self):
        for kind in ('capture', 'level'):
            for fail_close in (False, True):
                with self.subTest(kind=kind, fail_close=fail_close), tempfile.TemporaryDirectory() as directory:
                    sd = InputSD(fail_start=True, fail_close=fail_close)
                    backend = WindowsAudioBackend(sd=sd)
                    source = backend.recorder('0', ChannelMode.MIX) if kind == 'capture' else backend.level_input('0', ChannelMode.MIX)
                    args = (Path(directory) / 'capture.wav',) if kind == 'capture' else ()
                    with self.assertRaisesRegex(ComponentUnavailableError, 'Device busy -9985'):
                        source.start(*args)
                    self.assertTrue(sd.closed)
                    sd.fail_start = False
                    source.start(*args)
                    source.stop()


if __name__ == '__main__':
    unittest.main()
