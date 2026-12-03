import tempfile, unittest, wave, types
from pathlib import Path
import numpy as np
from cantante.audio.audio_types import ChannelMode
from cantante.audio.windows_backend import WindowsAudioBackend, resample_mono

class FakeSD:
    def query_devices(self):
        return [
            {'name':'Mic A','max_input_channels':2,'max_output_channels':0,'default_samplerate':48000.0},
            {'name':'Out A','max_input_channels':0,'max_output_channels':2,'default_samplerate':44100.0},
        ]

class WindowsBackendTests(unittest.TestCase):
    def test_lists_input_and_output_devices(self):
        backend=WindowsAudioBackend(sd=FakeSD())
        devices=backend.list_devices()
        self.assertEqual([(d.id,d.name,d.is_input,d.is_output) for d in devices],[('0','Mic A',True,False),('1','Out A',False,True)])

    def test_resample_mono_preserves_duration(self):
        source=np.arange(4800,dtype=np.float32)/4800
        result=resample_mono(source,48000,16000)
        self.assertEqual(len(result),1600)
        self.assertAlmostEqual(float(result[0]),float(source[0]),places=5)

    def test_right_channel_requires_stereo_device(self):
        backend=WindowsAudioBackend(sd=FakeSD())
        with self.assertRaisesRegex(ValueError,'canales'):
            backend.validate_input('0',ChannelMode.RIGHT,available_channels=1)

if __name__=='__main__': unittest.main()

class FakeStream:
    def __init__(self, callback, block): self.callback=callback; self.block=block; self.active=False
    def start(self): self.active=True; self.callback(self.block,len(self.block),None,None)
    def stop(self): self.active=False
    def close(self): pass

class FakeSDRuntime(FakeSD):
    def __init__(self): self.last_stream=None; self.play_calls=[]; self.stopped=False
    def check_output_settings(self, **kwargs): pass
    def InputStream(self, **kwargs):
        channels=kwargs['channels']
        base=np.array([[0.1,0.8],[0.2,0.6],[0.3,0.4],[0.4,0.2]],dtype=np.float32)
        block=np.tile(base,(300,1))[:,:channels]
        self.last_stream=FakeStream(kwargs['callback'],block); return self.last_stream
    def play(self,data,rate,device=None,blocking=False): self.play_calls.append((np.asarray(data),rate,device,blocking)); self.last_stream=types.SimpleNamespace(active=True)
    def stop(self): self.stopped=True; self.last_stream=types.SimpleNamespace(active=False)
    def get_stream(self): return self.last_stream

class WindowsRuntimeBehaviorTests(unittest.TestCase):
    def test_capture_writes_vosk_compatible_wav(self):
        import types, tempfile, wave
        sd=FakeSDRuntime(); backend=WindowsAudioBackend(sd=sd)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'capture.wav'; cap=backend.recorder('0',ChannelMode.MONO); cap.start(p); out=cap.stop()
            with wave.open(str(out),'rb') as w:
                self.assertEqual((w.getnchannels(),w.getsampwidth(),w.getframerate()),(1,2,16000))
    def test_show_level_input_reports_nonzero_rms(self):
        sd=FakeSDRuntime(); backend=WindowsAudioBackend(sd=sd); source=backend.level_input('0',ChannelMode.MONO); source.start()
        self.assertGreater(source.level(),0); source.stop()

class WindowsPlaybackSelectionTests(unittest.TestCase):
    def test_playback_targets_selected_output_device(self):
        sd=FakeSDRuntime(); backend=WindowsAudioBackend(sd=sd)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'voice.wav'
            with wave.open(str(p),'wb') as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(22050)
                w.writeframes((np.zeros(220,dtype='<i2')).tobytes())
            playback=backend.playback('1')
            playback.start(p)
            self.assertEqual(len(sd.play_calls),1)
            data,rate,device,blocking=sd.play_calls[0]
            self.assertEqual(rate,22050)
            self.assertEqual(device,1)
            self.assertFalse(blocking)
            self.assertTrue(playback.is_playing())
            playback.stop()
            self.assertTrue(sd.stopped)

class WindowsDefaultDeviceTests(unittest.TestCase):
    def test_default_input_uses_sounddevice_default_index_not_first_input(self):
        class SD(FakeSD):
            default=types.SimpleNamespace(device=(2,1))
            def query_devices(self):
                return [
                    {'name':'Other Mic','max_input_channels':1,'max_output_channels':0,'default_samplerate':44100.0},
                    {'name':'Speakers','max_input_channels':0,'max_output_channels':2,'default_samplerate':48000.0},
                    {'name':'Default Mic','max_input_channels':2,'max_output_channels':0,'default_samplerate':48000.0},
                ]
        backend=WindowsAudioBackend(sd=SD())
        self.assertEqual(backend.device('default',input=True).name,'Default Mic')
        self.assertEqual(backend.device('default',output=True).name,'Speakers')
