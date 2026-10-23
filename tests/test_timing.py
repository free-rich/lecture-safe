import json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from engine import Engine
from timing import profile, estimate

ROW={'path':str(Path('/synthetic/source.mkv').resolve()),'duration':100,'streams':[{'codec_type':'video','codec_name':'h264','width':1920,'height':1080,'avg_frame_rate':'30/1'}]}
def job(**kw):
    return dict(dict(id='abc',status='pending',sources=[ROW],duration=100,encoder='hevc_nvenc',bitrate=2500,crf=26,audio_mode='preserve',sample=None),**kw)
def reference(**kw):
    return dict(dict(job_id='previous',status='done',profile=profile(job()),duration=50,encode_seconds=10,validation_seconds=5,sample=[0,50],compare_seconds=4,elapsed_seconds=19),**kw)

class Timing(unittest.TestCase):
    def test_smart_sample_analysis_is_not_scaled_by_video_duration(self):
        target=job(strategy='smart',smart_quality='text',smart={'action':'encode'},duration=300,analysis_seconds=3)
        ref=reference(profile=profile(target),duration=30,encode_seconds=22,analysis_seconds=20,validation_seconds=1)
        result=estimate(target,[ref]);self.assertEqual(result['total_seconds'],33)
        self.assertEqual(result['encode_seconds'],23);self.assertEqual(result['analysis_seconds'],3)
        self.assertEqual(estimate(dict(target,analysis_seconds=0),[ref])['total_seconds'],30)
        old=dict(ref);old.pop('analysis_seconds');self.assertFalse(estimate(target,[old])['known'])
        self.assertFalse(estimate(dict(target,smart={'action':'hybrid'}),[ref])['known'])
    def test_exact_profile_estimates_include_full_decode(self):
        result=estimate(job(),[reference()])
        self.assertTrue(result['known']);self.assertEqual(result['total_seconds'],30)
        self.assertEqual(result['validation_seconds'],10)
        self.assertTrue(result['sample_based'])
        self.assertEqual(estimate(job(sample=[0,100]),[reference()])['total_seconds'],38)
    def test_different_settings_require_measurement(self):
        for change in [{'environment_id':'another-pc'},{'gpu_index':1},{'storage_id':'another-disk'},{'encoder':'libx265'},{'bitrate':1000},{'audio_mode':'mono'},{'normalization':{'fps':'30/1'}},{'sources':[dict(ROW,streams=[dict(ROW['streams'][0],width=1280)])]}]:
            self.assertFalse(estimate(job(**change),[reference()])['known'])
        self.assertFalse(estimate(job(),[reference(status='failed')])['known'])
    def test_weighted_reference_and_effective_quality(self):
        refs=[reference(),reference(duration=150,encode_seconds=30,validation_seconds=15)]
        self.assertEqual(estimate(job(),refs)['total_seconds'],30)
        a=job(encoder='libx265');b=job(encoder='libx265',bitrate=9000)
        self.assertEqual(profile(a),profile(b))
    def test_selection_and_history_survive_queue_removal(self):
        with tempfile.TemporaryDirectory() as tmp:
            e=Engine(tmp);e.catalog=[ROW];e.jobs=[job(status='done',encode_seconds=20,validation_seconds=10,speed=5,elapsed_seconds=32)];e.time_history=[reference(profile=profile(job(environment_id=e.environment['id'])))]
            self.assertEqual(e.estimate_selection([ROW['path']],encoder='hevc_nvenc')['known_seconds'],30)
            self.assertFalse(e.estimate_selection([ROW['path']],encoder='libx265')['known'])
            e.remove('abc');self.assertEqual(e.snapshot()['timing_summary']['history_seconds'],19)
            restored=Engine(tmp);self.assertEqual(restored.snapshot()['timing_summary']['history_seconds'],19)
    def test_clock_retries_and_offline_time_excluded(self):
        with tempfile.TemporaryDirectory() as tmp:
            e=Engine(tmp);j=job(elapsed_seconds=15);e.jobs=[j]
            entry={'job_id':j['id'],'elapsed_seconds':0,'status':'encoding'};e.time_history=[entry]
            e._clock={'job':j,'entry':entry,'base':15,'start':100,'phase':'encoding','phase_start':100}
            with patch('engine.time.monotonic',return_value=110):
                e.save();self.assertEqual(j['elapsed_seconds'],25);self.assertEqual(entry['elapsed_seconds'],10)
            j['status']='encoding';e._clock=None;e.save()
            with patch('engine.time.monotonic',return_value=999999):restored=Engine(tmp)
            self.assertEqual(restored.jobs[0]['elapsed_seconds'],25)
            self.assertEqual(restored.jobs[0]['status'],'interrupted')
            self.assertEqual(restored.time_history[0]['elapsed_seconds'],10)
    def test_live_remaining_and_partial_unknown_queue(self):
        with tempfile.TemporaryDirectory() as tmp:
            e=Engine(tmp);j=job(status='encoding',elapsed_seconds=0);e.jobs=[j,job(id='other',encoder='libx265')];e.time_history=[reference(profile=profile(job(environment_id=e.environment['id'])))]
            e._clock={'job':j,'entry':{'elapsed_seconds':0},'base':0,'start':100,'phase':'encoding','phase_start':100}
            e.progress={'remaining_seconds':7}
            with patch('engine.time.monotonic',return_value=105):snapshot=e.snapshot()
            self.assertEqual(snapshot['jobs'][0]['timing']['remaining_seconds'],17)
            self.assertEqual(snapshot['timing_summary']['unknown_count'],1)
            self.assertEqual(snapshot['timing_summary']['known_seconds'],17)
    def test_legacy_duration_migration_is_not_repeated(self):
        with tempfile.TemporaryDirectory() as tmp:
            old=job(status='done',encode_seconds=20,validation_seconds=10,speed=5)
            Path(tmp,'queue.json').write_text(json.dumps([old]))
            a=Engine(tmp);self.assertEqual(a.jobs[0]['elapsed_seconds'],30)
            self.assertTrue(a.jobs[0]['timing_approximate'])
            b=Engine(tmp);self.assertEqual(len(b.time_history),1)
            self.assertEqual(b.snapshot()['timing_summary']['history_seconds'],30)
