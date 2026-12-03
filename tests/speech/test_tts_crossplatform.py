import tempfile, unittest, wave
from array import array
from pathlib import Path
from cantante.audio.decode import decode_mp3_to_wav

class Decoded:
    nchannels=1
    sample_rate=22050
    samples=array('h',[0,1000,-1000,0])
class FakeMini:
    class SampleFormat: SIGNED16='signed16'
    def decode_file(self,*args,**kwargs): return Decoded()

class DecodeTests(unittest.TestCase):
    def test_miniaudio_decoder_writes_16bit_wav(self):
        with tempfile.TemporaryDirectory() as d:
            src=Path(d)/'a.mp3'; out=Path(d)/'a.wav'; src.write_bytes(b'x')
            decode_mp3_to_wav(src,out,miniaudio_module=FakeMini())
            with wave.open(str(out),'rb') as w:
                self.assertEqual(w.getnchannels(),1); self.assertEqual(w.getsampwidth(),2); self.assertEqual(w.getframerate(),22050)
                self.assertEqual(w.getnframes(),4)

if __name__=='__main__': unittest.main()
