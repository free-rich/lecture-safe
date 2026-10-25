import copy,tempfile,time,threading,unittest
from pathlib import Path
from unittest.mock import patch
from completed import Completed,stamp
from engine import Engine
class Catalog(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve()
        self.inputs=self.root/'input';self.inputs.mkdir();self.a=self.inputs/'lecture_part1.mkv';self.b=self.inputs/'lecture_part2.mkv'
        self.a.write_bytes(b'original A');self.b.write_bytes(b'original B');self.out=self.root/'result.mkv';self.out.write_bytes(b'result')
        self.job={'id':'done','status':'done','sample':None,'verified':'duration+streams+full_decode','sources':[{'path':str(p),**stamp(p)} for p in [self.a,self.b]],'output':str(self.out),'result_bytes':self.out.stat().st_size,'finished_at':time.time()}
    def history(self):return Completed(self.root/'history.json')
    def test_merge_completion_survives_queue_removal(self):
        h=self.history();h.capture([self.job]);h.capture([]);h=self.history()
        self.assertTrue(h.matches(self.a));self.assertTrue(h.matches(self.b))
    def test_preview_failure_unverified_and_missing_output_not_completed(self):
        for changes in [{'sample':[0,1]},{'status':'failed'},{'verified':None},{'output':str(self.root/'missing')}]:
            h=self.history();h.capture([{**self.job,**changes}]);self.assertFalse(h.matches(self.a))
    def test_changed_source_result_or_missing_result_reappear(self):
        h=self.history();h.capture([self.job]);self.a.write_bytes(b'changed original')
        self.assertFalse(h.matches(self.a));self.assertTrue(h.matches(self.b))
        self.out.write_bytes(b'changed output');self.assertFalse(h.matches(self.b))
        self.out.unlink();self.assertFalse(h.matches(self.b))
    def make_engine(self):
        with patch('engine.environment',return_value={'id':'test'}):e=Engine(self.root/'state')
        e.probe=lambda p:{'path':str(p),'duration':10,'streams':[],**stamp(p)}
        return e
    def test_remove_is_catalog_only_and_rescan_restores(self):
        e=self.make_engine();e.scan(self.inputs);self.assertEqual(len(e.candidates),1)
        e.jobs=[copy.deepcopy(self.job)];before=copy.deepcopy(e.jobs)
        self.assertEqual(e.remove_catalog([str(self.a)])['removed'],1)
        self.assertEqual(len(e.catalog),1);self.assertEqual(e.candidates,[]);self.assertEqual(e.jobs,before)
        self.assertEqual(self.a.read_bytes(),b'original A');e.scan(self.inputs);self.assertEqual(len(e.catalog),2)
        with self.assertRaises(ValueError):e.remove_catalog('bad')
    def test_scan_skips_probe_and_persists_after_queue_removal(self):
        e=self.make_engine();e.completed.capture([self.job]);e.jobs=[];e=self.make_engine();calls=[]
        e.probe=lambda p:calls.append(p) or {'path':str(p),'duration':10,'streams':[],**stamp(p)}
        self.assertEqual(e.scan(self.inputs,exclude_completed=True),[]);self.assertEqual(calls,[])
        self.out.unlink();self.assertEqual(len(e.scan(self.inputs,exclude_completed=True)),2)
        with self.assertRaises(ValueError):e.scan(self.inputs,exclude_completed='yes')
