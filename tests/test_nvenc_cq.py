import os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import codec_presets
from codec_presets import SPECS, fit_size, settings, video_options
from engine import Engine

FF=os.environ.get('FFMPEG','ffmpeg'); FP=os.environ.get('FFPROBE','ffprobe')

class CqProfile(unittest.TestCase):
    def test_quality_mode_arguments(self):
        opts=settings('hevc_cq_nvenc')
        self.assertEqual((opts['crf'],opts['preset']),(32,'p5'))
        args=video_options(dict(opts,encoder='hevc_cq_nvenc'))
        self.assertEqual(args[args.index('-c:v')+1],'hevc_nvenc')
        self.assertEqual(args[args.index('-rc')+1],'vbr');self.assertEqual(args[args.index('-cq')+1],'32')
        self.assertEqual(args[args.index('-b:v')+1],'0');self.assertEqual(args[args.index('-preset')+1],'p5')
        self.assertEqual(args.count('-b:v'),1)
        # The existing bitrate profile is unchanged for persisted jobs.
        old=video_options(dict(settings('hevc_nvenc'),encoder='hevc_nvenc'))
        self.assertEqual(old[old.index('-b:v')+1],'2500k');self.assertNotIn('-cq',old)
        self.assertEqual(SPECS['hevc_cq_nvenc']['extension'],'mkv')

    def test_videotoolbox_quality_profile(self):
        opts=settings('hevc_quality_videotoolbox');self.assertEqual(opts['crf'],55)
        args=video_options(dict(opts,encoder='hevc_quality_videotoolbox'))
        self.assertEqual(args[args.index('-c:v')+1],'hevc_videotoolbox');self.assertEqual(args[args.index('-q:v')+1],'55')
        self.assertEqual(args[args.index('-allow_sw')+1],'0');self.assertNotIn('-b:v',args)
        self.assertEqual(settings('hevc_quality_videotoolbox',crf=90)['crf'],90)
        with self.assertRaises(ValueError):settings('hevc_quality_videotoolbox',crf=0)
        with self.assertRaises(ValueError):settings('hevc_cq_nvenc',crf=60)
        spec=SPECS['hevc_quality_videotoolbox'];self.assertEqual((spec['platform'],spec['max_size'],spec['hwaccel']),('darwin',(1920,1080),'videotoolbox'))

    def test_fit_size(self):
        self.assertEqual(fit_size(2560,1440,(1920,1080)),[1920,1080])
        self.assertEqual(fit_size(3840,2160,(1920,1080)),[1920,1080])
        self.assertEqual(fit_size(1440,2560,(1920,1080)),[1080,1920])
        self.assertEqual(fit_size(2000,1125,(1920,1080)),[1920,1080])
        self.assertEqual(fit_size(2560,1600,(1920,1080)),[1728,1080])
        for w,h in ((1920,1080),(1728,1080),(1080,1920),(1280,720)):self.assertIsNone(fit_size(w,h,(1920,1080)))
        self.assertIsNone(fit_size(2560,1440,None))

class CqEngine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.base=Path(cls.tmp.name)
        cls.src=cls.base/'in';cls.src.mkdir()
        cls.big=cls.src/'wide.mkv';cls.small=cls.src/'small.mkv'
        for path,size in ((cls.big,'2560x1440'),(cls.small,'640x360')):
            subprocess.run([FF,'-v','error','-f','lavfi','-i','testsrc2=size='+size+':rate=24','-f','lavfi','-i','sine=frequency=440:sample_rate=48000','-t','2','-c:v','libx264','-preset','ultrafast','-g','24','-pix_fmt','yuv420p','-c:a','aac',str(path)],check=True)
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def setUp(self):
        self.area=Path(tempfile.mkdtemp(dir=self.base));self.e=Engine(self.area/'state',FF,FP);self.e.scan(self.src)
        self.out=self.area/'out';self.out.mkdir()

    def test_command_downscales_and_uses_cuda_decode(self):
        job=self.e.enqueue([str(self.big)],self.out,encoder='hevc_cq_nvenc')
        self.assertEqual(job['scale_to'],[1920,1080]);self.assertEqual(job['crf'],32)
        video=next(s for s in job['expected']['streams'] if s['codec_type']=='video')
        self.assertEqual((video['width'],video['height']),(1920,1080))
        cmd=self.e.command(job,self.out/'x.partial')
        self.assertEqual(cmd[cmd.index('-hwaccel')+1],'cuda');self.assertLess(cmd.index('-hwaccel'),cmd.index('-i'))
        self.assertEqual(cmd[cmd.index('-vf')+1],'scale=1920:1080:flags=lanczos')
        self.assertEqual(cmd[cmd.index('-cq')+1],'32')
        small=self.e.enqueue([str(self.small)],self.out,encoder='hevc_cq_nvenc')
        self.assertNotIn('scale_to',small);self.assertNotIn('-vf',self.e.command(small,self.out/'y.partial'))
        self.assertEqual(self.e.estimate_bytes(job),max(64*1024**2,int(self.big.stat().st_size*1.25)))

    def test_videotoolbox_command_on_mac(self):
        with patch('engine.sys.platform','darwin'):
            job=self.e.enqueue([str(self.big)],self.out,encoder='hevc_quality_videotoolbox')
        cmd=self.e.command(job,self.out/'v.partial')
        self.assertEqual(cmd[cmd.index('-hwaccel')+1],'videotoolbox');self.assertEqual(cmd[cmd.index('-vf')+1],'scale=1920:1080:flags=lanczos')
        self.assertEqual(cmd[cmd.index('-q:v')+1],'55')
        with patch('engine.sys.platform','win32'):
            with self.assertRaisesRegex(ValueError,'Mac'):
                self.e.enqueue([str(self.big)],self.out,encoder='hevc_quality_videotoolbox')

    def test_mixed_resolution_merge_rejected(self):
        with self.assertRaisesRegex(ValueError,'해상도가 다른'):
            self.e.enqueue([str(self.big),str(self.small)],self.out,encoder='hevc_cq_nvenc',approved=True,normalize=True)

    def test_downscaled_result_passes_full_validation(self):
        # NVENC is not available here, so exercise the same scale/validation path with x265.
        patched=dict(SPECS['libx265'],max_size=(1920,1080))
        with patch.dict(codec_presets.SPECS,{'libx265':patched}):
            job=self.e.enqueue([str(self.big)],self.out,encoder='libx265',preset='ultrafast')
            self.e.start();self.e.worker.join(120)
        self.assertEqual(job['status'],'done',job.get('error'))
        info=self.e.probe(job['output']);v=next(s for s in info['streams'] if s['codec_type']=='video')
        self.assertEqual((v['width'],v['height']),(1920,1080))
        self.assertTrue(self.big.exists())
