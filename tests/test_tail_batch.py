import tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from engine import Engine, fingerprint
class Batch(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()
        with patch('engine.environment',return_value={'id':'test'}):self.e=Engine(self.root/'state')
        self.paths=[]
        for i in range(3):
            p=self.root/f'{i}.mkv';p.write_bytes(b'original');self.paths.append(str(p))
        self.e.catalog=[dict(path=p,duration=600,streams=[],**fingerprint(p)) for p in self.paths]
    def fake(self,ff,row,*args):
        i=self.paths.index(row['path'])
        return dict(suggested_end=400 if i<2 else None,both=i==0,all_audio_silent=i==0)
    def test_auto_rule_cache_and_changed_file(self):
        with patch('engine.analyze_tail_media',side_effect=self.fake) as run:
            b=self.e.analyze_tails(self.paths,auto_apply=True)
            self.assertEqual((b['completed'],b['review'],b['no_candidate']),(3,1,1))
            self.assertEqual(list(b['cuts']),[self.paths[0]])
            self.assertTrue(b['cuts'][self.paths[0]]['approved'])
            self.assertEqual(run.call_count,3)
            b=self.e.analyze_tails(self.paths,auto_apply=False)
            self.assertEqual(b['cached'],3);self.assertEqual(run.call_count,3)
            self.assertFalse(b['cuts'][self.paths[0]]['approved'])
            Path(self.paths[0]).write_bytes(b'changed')
            b=self.e.analyze_tails(self.paths)
            self.assertEqual((b['cached'],b['failed']),(2,1))
    def test_stop_preserves_completed_and_resume(self):
        def fake(*args):
            result=self.fake(*args)
            if args[1]['path']==self.paths[1]:self.e.tail_stop.set()
            return result
        with patch('engine.analyze_tail_media',side_effect=fake):b=self.e.analyze_tails(self.paths,auto_apply=True)
        self.assertEqual((b['status'],b['completed']),('stopped',1))
        with patch('engine.analyze_tail_media',side_effect=self.fake):b=self.e.analyze_tails(self.paths)
        self.assertEqual(b['status'],'done');self.assertGreaterEqual(b['cached'],1)
    def test_short_threshold_not_auto_approved(self):
        with patch('engine.analyze_tail_media',side_effect=self.fake):b=self.e.analyze_tails(self.paths,min_idle=2,auto_apply=True)
        self.assertEqual(b['cuts'],{})
    def test_cache_persists(self):
        with patch('engine.analyze_tail_media',side_effect=self.fake):self.e.analyze_tails(self.paths)
        with patch('engine.environment',return_value={'id':'test'}):other=Engine(self.root/'other')
        from shutil import copyfile
        copyfile(self.e.tail_db,other.tail_db)
        with patch('engine.environment',return_value={'id':'test'}):other=Engine(self.root/'other')
        other.catalog=self.e.catalog
        with patch('engine.analyze_tail_media') as run:b=other.analyze_tails(self.paths)
        self.assertEqual(b['cached'],3);run.assert_not_called()
