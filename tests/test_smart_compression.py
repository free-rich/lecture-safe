import copy
import json
import os
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
import smart_compression as smart
from engine import Engine
from codec_presets import video_options,settings

FF=os.environ.get('FFMPEG','ffmpeg');FP=os.environ.get('FFPROBE','ffprobe')

def row(rate=600,codec='h264',width=1920,height=1080,fps='30/1',duration=100):
    return dict(path='sample.mkv',size=int(rate*1000*duration/8),duration=duration,streams=[dict(codec_type='video',codec_name=codec,width=width,height=height,avg_frame_rate=fps)])

class SmartPolicy(unittest.TestCase):
    def calibrate(self, directory, scores):
        from unittest.mock import Mock
        r=row(3000);r.update(trim_start=0,trim_end=90)
        j=dict(id='test',output=str(Path(directory)/'result.mkv'),sources=[r],duration=90,encoder='libx265',strategy='smart',smart_quality='balanced',audio_mode='preserve',sample=None,normalization=None)
        e=Mock();e.smart_cache={};e.environment={'id':'synthetic'};e.progress={}
        e.command.side_effect=lambda sub,clip:[str(clip)]
        e.run_process.side_effect=lambda cmd,*args:Path(cmd[0]).write_bytes(b'x'*100)
        e.probe.return_value={'duration':6}
        with patch('smart_compression.metrics',side_effect=scores),patch('smart_compression.shutil.disk_usage',return_value=type('Disk',(),{'free':1024**3})()):
            e.lock=threading.RLock()
            smart.prepare(e,j,Path(directory)/'test.log')
        return j,e
    def test_balanced_tries_higher_quality_without_lowering_threshold(self):
        with tempfile.TemporaryDirectory() as d:
            scores=[{'pixel':.99,'edge':.935}]*9+[{'pixel':.995,'edge':.95}]*6
            j,e=self.calibrate(d,scores)
            self.assertEqual([t['rate']['value'] for t in j['smart']['trials']],[29,26,23,20,17])
            self.assertEqual(j['smart_rate']['value'],20)
            self.assertEqual(j['smart']['threshold'],{'ssim':.975,'edge':.94})
            self.assertEqual(j['smart']['action'],'encode')
    def test_balanced_success_does_not_run_extra_candidates(self):
        with tempfile.TemporaryDirectory() as d:
            j,e=self.calibrate(d,[{'pixel':.99,'edge':.95}]*9)
            self.assertEqual([t['rate']['value'] for t in j['smart']['trials']],[29,26,23])
            self.assertEqual(j['smart_rate']['value'],29)
    def test_unpreservable_review_keeps_all_failure_scores(self):
        captured=[]
        original=smart.preserve
        def preserve(e,j,reason):
            captured.append(j)
            return original(e,j,reason)
        with tempfile.TemporaryDirectory() as d,patch('smart_compression.preserve',side_effect=preserve):
            with self.assertRaises(smart.ReviewRequired):self.calibrate(d,[{'pixel':.99,'edge':.93}]*15)
            j=captured[0]
            self.assertEqual(j['smart']['action'],'review')
            self.assertEqual(len(j['smart']['trials']),5)
            self.assertTrue(all(not t['passed'] for t in j['smart']['trials']))
            self.assertFalse(Path(j['output']).exists())
    def test_compact_is_resolution_fps_and_codec_aware(self):
        self.assertTrue(smart.compact(row()));self.assertFalse(smart.compact(row(2500)))
        self.assertFalse(smart.compact(row(codec='ffv1')));self.assertFalse(smart.compact(row(600,width=320,height=180)))
    def test_windows_respect_approved_cuts_and_preview(self):
        r=row(duration=1000);r.update(trim_start=120,trim_end=600)
        w=smart.windows(r);self.assertEqual(len(w),3)
        self.assertTrue(all(120<=t and t+d<=600 for t,d in w))
        self.assertTrue(all(30<=t and t+d<=45 for t,d in smart.windows(r,[30,15])))
    def test_source_budget_scales_edited_duration(self):
        r=row();r.update(trim_start=20,trim_end=50)
        self.assertEqual(smart.source_budget({'sources':[r]}),r['size']*.3)
    def test_quality_modes_do_not_use_fixed_2500k(self):
        for encoder in smart.SUPPORTED:
            j=dict(settings(encoder),encoder=encoder,smart_rate=smart.rates(encoder,'text')[0])
            opts=video_options(j);self.assertNotIn('2500k',opts)
            if encoder=='hevc_videotoolbox':self.assertIn('-q:v',opts);self.assertNotIn('-b:v',opts)
            if encoder=='hevc_nvenc':self.assertIn('-cq',opts);self.assertEqual(opts[opts.index('-b:v')+1],'0')
    def test_copy_does_not_ignore_edit_or_audio_request(self):
        e=type('E',(),{'signature':staticmethod(lambda r:r['streams'])})()
        j={'sources':[row()],'audio_mode':'mono'};self.assertFalse(smart.can_copy(e,j))
        j['audio_mode']='preserve';j['sources'][0]['trim_start']=1;self.assertFalse(smart.can_copy(e,j))
    def test_mixed_merge_is_reviewed_before_transcoding(self):
        e=type('E',(),{'signature':staticmethod(lambda r:r['streams'])})();j={'strategy':'smart','encoder':'libx265','smart_quality':'text','audio_mode':'stereo','sources':[row(600),row(3000)]}
        with self.assertRaisesRegex(smart.ReviewRequired,'섞인 병합'):smart.prepare(e,j,None)
    def test_actual_growth_falls_back_only_if_preservable(self):
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as tmp:
            part=Path(tmp)/'app-owned.partial';part.write_bytes(b'x'*200)
            e=Mock();e.signature.side_effect=lambda r:r['streams'];e.command.return_value=['copy'];e.run_process.side_effect=lambda *args:part.write_bytes(b'x'*100)
            r=row();r['size']=100
            j={'strategy':'smart','sources':[r],'audio_mode':'preserve','duration':100,'smart':{'action':'encode'},'normalization':None}
            smart.guard_result(e,j,part,None);self.assertEqual(j['smart']['action'],'copy');e.run_process.assert_called_once()
    def test_rejected_unpreservable_output_is_removed_not_published(self):
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as tmp:
            part=Path(tmp)/'app-owned.partial';part.write_bytes(b'x'*200)
            r=row();r['size']=100
            j={'strategy':'smart','sources':[r],'audio_mode':'stereo','smart':{'action':'encode'}}
            e=Mock()
            with self.assertRaises(smart.ReviewRequired):smart.guard_result(e,j,part,None)
            self.assertFalse(part.exists());e.run_process.assert_not_called()
    def test_smart_space_reservation_does_not_assume_2500kbps(self):
        e=type('E',(),{'signature':staticmethod(Engine.signature)})()
        r=row();j=dict(encoder='hevc_videotoolbox',sources=[r],duration=100,strategy='smart',audio_mode='preserve',normalization=None)
        self.assertEqual(Engine.estimate_bytes(e,j),int(r['size']*1.05))
        r2=row(5000);j['sources']=[r2]
        self.assertEqual(Engine.estimate_bytes(e,j),r2['size']*2)
    def test_dashboard_omits_bulk_sample_details_but_keeps_decision_metrics(self):
        info={'action':'encode','trials':[{'min_ssim':.99,'samples':[{'path':'source','start':1}]}]}
        visible=smart.public(info)
        self.assertEqual(visible['trials'][0]['sample_count'],1);self.assertEqual(visible['trials'][0]['min_ssim'],.99)
        self.assertNotIn('samples',visible['trials'][0]);self.assertIn('samples',info['trials'][0])
    def test_low_quality_candidates_fail_even_if_small(self):
        self.assertGreater(smart.TIERS['text']['ssim'],smart.TIERS['balanced']['ssim'])
        self.assertGreater(smart.TIERS['text']['edge'],smart.TIERS['balanced']['edge'])

class SmartIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.base=Path(cls.tmp.name).resolve();cls.inputs=cls.base/'original';cls.inputs.mkdir()
        cls.small=cls.inputs/'small.mkv';cls.large=cls.inputs/'large.mkv'
        subprocess.run([FF,'-v','error','-f','lavfi','-i','color=c=white:size=320x180:rate=24','-f','lavfi','-i','sine=frequency=440:sample_rate=44100','-t','4','-c:v','libx264','-g','24','-level:v','3.0','-c:a','aac','-b:a','64k','-ac','1',str(cls.small)],check=True)
        subprocess.run([FF,'-v','error','-f','lavfi','-i','testsrc2=size=320x180:rate=24','-t','8','-c:v','ffv1',str(cls.large)],check=True)
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def setUp(self):
        self.area=self.base/self._testMethodName;self.area.mkdir();self.e=Engine(self.area/'state',FF,FP);self.e.scan(self.inputs);self.out=self.area/'converted'
    def run_job(self,path,**kw):
        j=self.e.enqueue([str(path)],str(self.out),encoder='libx265',strategy='smart',**kw)
        self.e.start();self.e.worker.join(120);self.assertFalse(self.e.worker.is_alive());self.assertEqual(j['status'],'done',j.get('error'));return j
    def test_compact_approved_trimmed_merge_is_automatically_calibrated(self):
        folder=self.area/'original';folder.mkdir();a=folder/'part1.mkv';b=folder/'part2.mkv'
        subprocess.run([FF,'-v','error','-f','lavfi','-i','color=c=white:size=320x180:rate=24','-f','lavfi','-i','sine=frequency=440:sample_rate=44100','-t','12','-c:v','libx264','-c:a','aac','-b:a','192k','-ac','1',str(a)],check=True)
        __import__('shutil').copyfile(a,b);self.e.scan(folder)
        before={p:p.read_bytes() for p in (a,b)}
        self.assertTrue(all(smart.compact(r) for r in self.e.catalog))
        j=self.e.enqueue([str(a),str(b)],str(self.out),encoder='libx265',strategy='smart',approved=True,normalize=True,audio_mode='mono',cuts={str(a):{'start':1,'end':10,'approved':True},str(b):{'start':0,'end':9,'approved':True}})
        self.e.start();self.e.worker.join(120);self.assertFalse(self.e.worker.is_alive());self.assertEqual(j['status'],'done',j.get('error'))
        self.assertEqual(j['smart']['action'],'encode');self.assertAlmostEqual(j['result_duration'],18,delta=1);self.assertEqual(j['result_codec'],'hevc')
        self.assertEqual(j['verified'],'duration+streams+full_decode');self.assertLess(j['result_bytes'],smart.source_budget(j)*.9)
        self.assertTrue(all(p.read_bytes()==data for p,data in before.items()))

    def packet_hashes(self,path):
        d=json.loads(subprocess.check_output([FP,'-v','error','-select_streams','v','-show_packets','-show_data_hash','sha256','-of','json',str(path)]))
        return [p['data_hash'] for p in d['packets']]
    def frame_hashes(self,path):
        text=subprocess.check_output([FF,'-v','error','-i',str(path),'-map','0:v:0','-f','framemd5','-'],text=True)
        return [line.rsplit(',',1)[-1].strip() for line in text.splitlines() if line and not line.startswith('#')]
    def test_compact_preserves_original_coded_packets(self):
        j=self.run_job(self.small);self.assertEqual(j['smart']['action'],'copy');self.assertEqual(j['result_codec'],'h264')
        self.assertEqual(self.packet_hashes(self.small),self.packet_hashes(j['output']))
        self.assertFalse(self.e.snapshot()['estimates'],'Copy throughput must not become a legacy encoder estimate')
    def test_compact_trailing_cut_preserves_packets_and_decodes(self):
        before=self.small.read_bytes()
        j=self.e.enqueue([str(self.small)],str(self.out),encoder='libx265',strategy='smart',cuts={str(self.small):{'start':0,'end':2,'approved':True}})
        self.e.start();self.e.worker.join(60)
        self.assertEqual(j['status'],'done',j.get('error'));self.assertEqual(j['smart']['action'],'copy')
        packets=self.packet_hashes(j['output'])
        self.assertEqual(packets,self.packet_hashes(self.small)[:len(packets)])
        self.assertAlmostEqual(j['result_duration'],2,delta=.3)
        self.assertEqual(j['verified'],'duration+streams+full_decode');self.assertEqual(before,self.small.read_bytes())
    def test_compact_trailing_cut_merge_preserves_order_and_frames(self):
        import shutil
        second=self.area/'second-prefix.mkv';shutil.copyfile(self.small,second)
        self.e.catalog.append(self.e.probe(second));before=self.small.read_bytes()
        j=self.e.enqueue([str(self.small),str(second)],str(self.out),encoder='libx265',strategy='smart',approved=True,cuts={str(self.small):{'start':0,'end':2,'approved':True},str(second):{'start':0,'end':3,'approved':True}})
        self.e.start();self.e.worker.join(60)
        self.assertEqual(j['status'],'done',j.get('error'));self.assertEqual(j['smart']['action'],'copy')
        self.assertAlmostEqual(j['result_duration'],5,delta=.5)
        expected=[]
        for length in (2,3):
            prefix=self.area/f'expected-prefix-{length}.mkv'
            subprocess.run([FF,'-v','error','-ss','0','-i',str(self.small),'-t',str(length),'-map','0','-c','copy',str(prefix)],check=True)
            expected.extend(self.frame_hashes(prefix))
        # Concat may rewrite compressed headers; every decoded retained frame must match. The in-concat outpoint cut may drop the
        # last few reordered frames (<=3 per approved cut, about 0.1 s) because it cuts on packet DTS; the safety margin covers it.
        got=self.frame_hashes(j['output'])
        self.assertLessEqual(len(expected)-len(got),6);self.assertGreater(len(got),len(expected)-7)
        self.assertTrue(set(got)<=set(expected))
        self.assertEqual(j['verified'],'duration+streams+full_decode');self.assertEqual(before,self.small.read_bytes())
        self.assertFalse(Path(j['output']+'.copy-segments').exists())
    def test_approved_compact_merge_preserves_packets_and_streams(self):
        import shutil
        second=self.area/'second.mkv';shutil.copyfile(self.small,second)
        self.e.catalog.append(self.e.probe(second))
        j=self.e.enqueue([str(self.small),str(second)],str(self.out),encoder='libx265',strategy='smart',approved=True,normalize=True)
        self.e.start();self.e.worker.join(60);self.assertEqual(j['status'],'done',j.get('error'));self.assertEqual(j['smart']['action'],'copy')
        self.assertEqual(self.frame_hashes(j['output']),self.frame_hashes(self.small)*2)
        self.assertEqual(self.e.probe(j['output'])['streams'][1]['sample_rate'],'44100')
        self.assertIsNone(j['normalization'])
    def test_large_auto_trials_choose_measured_quality_or_safe_copy(self):
        j=self.run_job(self.large,smart_quality='balanced')
        trials=j['smart']['trials']
        self.assertEqual(len(trials),3 if any(t['passed'] for t in trials[:3]) else 5)
        for t in j['smart']['trials']:
            self.assertEqual(len(t['samples']),3);self.assertTrue(0<=t['min_ssim']<=1);self.assertTrue(0<=t['min_edge']<=1)
        if j['smart']['action']=='encode':
            self.assertLessEqual(j['result_bytes'],self.large.stat().st_size*.9)
            self.assertEqual(j['result_codec'],'hevc')
        else:self.assertEqual(self.packet_hashes(self.large),self.packet_hashes(j['output']))
        self.assertTrue((self.e.root/'smart-cache.json').exists());self.assertFalse(list(self.out.glob('.ls-temp-*')))
        with patch('smart_compression.metrics',side_effect=AssertionError('must reuse measured cache')):
            reused=self.run_job(self.large,smart_quality='balanced')
        self.assertTrue(reused['smart']['cached'])
    def test_compatible_h264_mixed_merge_preserves_small_frames(self):
        # Same encoder headers/FPS/stream layout, only the amount of detail differs.
        other=self.area/'large-compatible.mkv'
        subprocess.run([FF,'-v','error','-f','lavfi','-i','testsrc2=size=320x180:rate=24','-f','lavfi','-i','sine=frequency=440:sample_rate=44100','-t','4','-c:v','libx264','-g','24','-level:v','3.0','-crf','23','-c:a','aac','-b:a','64k','-ac','1',str(other)],check=True)
        self.e.catalog.append(self.e.probe(other))
        # If real headers differ, the preservation rule must review, never force transcode small video.
        same=self.e.signature(self.e.probe(other))==self.e.signature(self.e.probe(self.small))
        j=self.e.enqueue([str(self.small),str(other)],str(self.out),encoder='libx265',strategy='smart',approved=True,normalize=True,smart_quality='balanced')
        self.e.start();self.e.worker.join(120)
        self.assertTrue(same,'Fixture must exercise the compatible hybrid path')
        if same:
            self.assertEqual(j['status'],'done',j.get('error'));self.assertIn(j['smart']['action'],('hybrid','copy'))
            self.assertEqual(self.frame_hashes(j['output'])[:len(self.frame_hashes(self.small))],self.frame_hashes(self.small))
        else:self.assertEqual(j['status'],'needs_review')
    def test_incompatible_compact_merge_is_reviewed_and_queue_continues(self):
        other=self.area/'different-audio.mkv'
        subprocess.run([FF,'-v','error','-i',str(self.small),'-c:v','copy','-c:a','aac','-b:a','64k','-ar','48000',str(other)],check=True)
        self.e.catalog.append(self.e.probe(other))
        review=self.e.enqueue([str(self.small),str(other)],str(self.out),encoder='libx265',strategy='smart',approved=True,normalize=True)
        passed=self.e.enqueue([str(self.small)],str(self.out),encoder='libx265',strategy='smart')
        self.e.start();self.e.worker.join(60)
        self.assertEqual(review['status'],'needs_review');self.assertFalse(Path(review['output']).exists())
        self.assertEqual(passed['status'],'done',passed.get('error'))
    def test_long_gop_audio_does_not_inflate_sample_duration(self):
        long=self.area/'long-gop.mkv'
        subprocess.run([FF,'-v','error','-f','lavfi','-i','testsrc2=size=320x180:rate=24','-f','lavfi','-i','sine=frequency=440:sample_rate=44100','-t','12','-c:v','libx264','-crf','15','-g','250','-c:a','aac','-b:a','64k','-ac','1',str(long)],check=True)
        self.e.catalog.append(self.e.probe(long));j=self.run_job(long,smart_quality='balanced')
        trials=j['smart']['trials']
        self.assertEqual(len(trials),3 if any(t['passed'] for t in trials[:3]) else 5)
        self.assertTrue(all(len(t['samples'])==3 for t in j['smart']['trials']))
    def test_copy_mode_rejects_editing(self):
        with self.assertRaises(ValueError):self.e.enqueue([str(self.small)],str(self.out),strategy='copy',cuts={str(self.small):{'start':1,'end':3,'approved':True}})
    def test_copy_mode_allows_approved_tail_cut_only(self):
        before=self.small.read_bytes()
        j=self.e.enqueue([str(self.small)],str(self.out),encoder='libx265',strategy='copy',cuts={str(self.small):{'start':0,'end':2,'approved':True}})
        self.e.start();self.e.worker.join(120);self.assertEqual(j['status'],'done',j.get('error'))
        self.assertEqual(j['smart']['action'],'copy');self.assertEqual(j['result_codec'],'h264');self.assertAlmostEqual(j['result_duration'],2,delta=.5)
        self.assertEqual(self.small.read_bytes(),before)
        with self.assertRaises(ValueError):self.e.enqueue([str(self.small)],str(self.out),strategy='copy',cuts={str(self.small):{'start':0,'end':2,'approved':False}})

if __name__=='__main__':unittest.main()
