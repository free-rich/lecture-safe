import copy
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock
from scheduling import Scheduler, identity, key, date_of


class FakeEngine:
    def __init__(self, root):
        self.root = root; root.mkdir()
        self.jobs = []; self.worker = None; self.lock = threading.RLock()
        self.output_folders = set(); self.catalog = []; self.candidates = []; self.message = '사용자 분석 유지'; self.input_root = None
        self.start = Mock()
    def remember_output(self, p): self.output_folders.add(str(p))
    def validate_output(self, out, inp):
        if out == inp or inp.is_relative_to(out): raise ValueError('입출력 겹침')
    def probe(self, p): return identity(p)
    def enqueue(self, **kwargs):
        j = dict(kwargs); j.update(id=str(len(self.jobs)), status='pending', output=str(Path(kwargs['output'])/('result'+str(len(self.jobs))+'.mkv')))
        self.jobs.append(j); return j


class SchedulingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name).resolve(); self.folder = self.base/'input'; self.folder.mkdir()
        self.now = 2_000_000_000
        self.e = FakeEngine(self.base/'state'); self.busy = threading.Lock()
        self.s = Scheduler(self.e, self.busy, clock=lambda: self.now)
    def file(self, name):
        p = self.folder/name; p.parent.mkdir(exist_ok=True,parents=True); p.write_bytes(b'synthetic')
        os.utime(p,(self.now-1000,self.now-1000)); return str(p)
    def create(self, **kw):
        return self.s.create(**dict({'folders':[str(self.folder)],'output':str(self.folder/'converted')},**kw))
    def run_schedule(self, sid): self.s.action('run',sid); self.s.tick()
    def test_same_day_requires_ordered_approval(self):
        a=self.file('2026-05-21 01.mkv'); b=self.file('2026-05-21 02.mp4')
        s=self.create(auto_start=True); self.run_schedule(s['id'])
        g=self.s.find(s['id'])['groups'][0]; self.assertEqual(g['status'],'review'); self.assertFalse(self.e.jobs)
        with self.assertRaises(ValueError):self.s.action('approve',s['id'],group=g['id'],paths=[a,b],merge=True)
        self.s.action('approve',s['id'],group=g['id'],paths=[b,a],merge=True,approved=True,normalize=True)
        self.s.tick(); self.assertEqual(self.e.jobs[0]['paths'],[b,a]); self.assertTrue(self.e.jobs[0]['normalize'])
        self.e.start.assert_called_once_with(automatic=True,resume_interrupted=False)
    def test_individual_choice_and_partial_selection(self):
        a=self.file('2026-01-01 1.mkv'); b=self.file('2026-01-01 2.mkv')
        s=self.create(); self.run_schedule(s['id']); g=self.s.find(s['id'])['groups'][0]
        self.s.action('approve',s['id'],group=g['id'],paths=[a],merge=False)
        self.s.tick(); self.assertEqual(self.e.jobs[0]['paths'],[a]); self.assertEqual(self.s.find(s['id'])['groups'][1]['files'][0]['path'],b)
    def test_watcher_waits_for_stability_and_excludes_nested_output(self):
        self.file('lecture.mkv'); self.file('converted/result.mkv')
        s=self.create(mode='watch',auto_start=True); self.s.tick(); self.assertFalse(self.e.jobs)
        self.now+=119;self.s.tick(); self.assertFalse(self.e.jobs)
        self.now+=31;self.s.tick(); self.assertEqual(len(self.e.jobs),1)
        self.now+=150;self.s.tick(); self.assertEqual(len(self.e.jobs),1)
    def test_changed_recording_resets_stability(self):
        p=Path(self.file('recording.mkv'));s=self.create(mode='watch');self.s.tick();self.now+=130
        p.write_bytes(b'longer synthetic');self.s.tick();self.assertFalse(self.e.jobs)
        self.now+=130;self.s.tick();self.assertEqual(len(self.e.jobs),1)
    def test_same_day_all_siblings_must_settle(self):
        self.file('2026-02-02 1.mkv');s=self.create(mode='watch');self.s.tick();self.now+=130
        self.file('2026-02-02 2.mkv');self.s.tick();self.assertFalse(self.s.find(s['id'])['groups'])
        self.now+=130;self.s.tick();self.assertEqual(len(self.s.find(s['id'])['groups'][0]['files']),2)
    def test_late_segment_requires_review(self):
        self.file('2026-02-02 1.mkv');s=self.create();self.run_schedule(s['id']);self.file('2026-02-02 2.mkv');self.run_schedule(s['id'])
        self.assertEqual(len(self.e.jobs),1);self.assertEqual(self.s.find(s['id'])['groups'][-1]['status'],'review')
    def test_persisted_ledger_survives_job_removal(self):
        self.file('lecture.mkv');s=self.create();self.run_schedule(s['id']);self.e.jobs.clear()
        self.s=Scheduler(self.e,self.busy,clock=lambda:self.now);new=self.create();self.run_schedule(new['id']);self.assertFalse(self.e.jobs)
    def test_crash_recovers_claim_from_queue(self):
        p=self.file('lecture.mkv');s=self.create();self.run_schedule(s['id']);self.s.data['ledger']={};self.s.save()
        recovered=Scheduler(self.e,self.busy,clock=lambda:self.now);self.assertIn(key(identity(p)),recovered.data['ledger'])
    def test_never_stops_active_worker_or_uses_shared_catalog(self):
        self.file('lecture.mkv');s=self.create();self.e.worker=Mock();self.e.worker.is_alive.return_value=True
        self.run_schedule(s['id']);self.assertFalse(self.e.jobs)
        self.e.worker=None;before=(self.e.catalog,self.e.candidates,self.e.input_root,self.e.message);self.s.tick()
        self.assertEqual((self.e.catalog,self.e.candidates,self.e.input_root,self.e.message),before)
    def test_queue_pause_prevents_schedule_from_reenabling_dispatch(self):
        a=self.file('solo.mkv')
        saved=self.s.create(files=[a],output=str(self.base/'out'),auto_start=True)
        self.s.action('run',saved['id']);self.e.queue_paused=True;self.s.tick()
        self.assertEqual(len(self.e.jobs),1);self.e.start.assert_not_called()
        self.e.queue_paused=False;self.s.tick()
        self.e.start.assert_called_once_with(automatic=True,resume_interrupted=False)

    def test_busy_and_pause(self):
        self.file('lecture.mkv');s=self.create();self.s.action('run',s['id']);self.busy.acquire();self.s.tick();self.busy.release();self.assertFalse(self.e.jobs)
        self.s.action('pause',paused=True);self.s.tick();self.assertFalse(self.e.jobs)
        self.s.action('pause',paused=False);self.s.tick();self.assertEqual(len(self.e.jobs),1)
    def test_pause_during_preparation_prevents_automatic_start(self):
        self.file('lecture.mkv');s=self.create(auto_start=True);self.s.action('run',s['id'])
        entered=threading.Event();release=threading.Event();probe=self.e.probe
        def blocked(path):entered.set();release.wait(5);return probe(path)
        self.e.probe=blocked
        worker=threading.Thread(target=self.s.tick);worker.start();self.assertTrue(entered.wait(5))
        pauser=threading.Thread(target=lambda:self.s.action('pause',paused=True));pauser.start()
        self.assertTrue(self.s.pause_requested.wait(5));release.set();worker.join(5);pauser.join(5)
        self.assertFalse(worker.is_alive());self.assertFalse(pauser.is_alive())
        self.e.start.assert_not_called();self.assertTrue(self.s.snapshot()['paused'])

    def test_due_once_catches_up_after_restart(self):
        self.file('lecture.mkv');at=__import__('datetime').datetime.fromtimestamp(self.now+60).isoformat()
        s=self.create(mode='once',at=at);self.s.tick();self.assertFalse(self.e.jobs)
        self.now+=120;self.s=Scheduler(self.e,self.busy,clock=lambda:self.now);self.s.tick();self.assertEqual(len(self.e.jobs),1)
        self.now+=120;self.s.tick();self.assertEqual(len(self.e.jobs),1)
    def test_explicit_cross_date_merge_preserves_order(self):
        a=self.file('2026-01-01.mkv');b=self.file('2026-01-02.mkv')
        s=self.s.create(files=[b,a],output=str(self.folder/'converted'),custom_merge=True)
        self.run_schedule(s['id']);g=self.s.find(s['id'])['groups'][0];self.assertEqual([r['path'] for r in g['files']],[b,a]);self.assertEqual(g['status'],'review')
    def test_changed_approved_source_is_rejected(self):
        a=self.file('2026-01-01 a.mkv');b=self.file('2026-01-01 b.mkv');s=self.create();self.run_schedule(s['id']);g=self.s.find(s['id'])['groups'][0]
        self.s.action('approve',s['id'],group=g['id'],paths=[a,b],merge=True,approved=True);Path(a).write_bytes(b'changed')
        self.s.tick();self.assertFalse(self.e.jobs);self.assertEqual(g['status'],'failed')
    def test_invalid_inputs_and_dates(self):
        self.assertIsNone(date_of('2026-99-99.mkv'));self.assertEqual(date_of('lecture-20260521-part2.mkv'),'2026-05-21')
        with self.assertRaises(ValueError):self.create(output='')
        with self.assertRaises(ValueError):self.create(custom_merge=True)
    def test_late_segment_review_survives_schedule_and_queue_removal(self):
        self.file('2026-03-03 1.mkv');s=self.create();self.run_schedule(s['id']);self.e.jobs.clear();self.s.action('remove',s['id'])
        self.file('2026-03-03 2.mkv');s=self.create();self.run_schedule(s['id'])
        self.assertFalse(self.e.jobs);self.assertEqual(self.s.find(s['id'])['groups'][0]['status'],'review')

    def test_remove_preserves_jobs_and_files(self):
        p=self.file('lecture.mkv');s=self.create();self.run_schedule(s['id']);self.s.action('remove',s['id'])
        self.assertEqual(len(self.e.jobs),1);self.assertTrue(Path(p).exists());self.assertFalse(self.s.snapshot()['schedules'])
    def test_snapshot_does_not_expose_observation_cache(self):
        self.file('lecture.mkv');s=self.create(mode='watch');self.s.tick()
        self.assertNotIn('observed',self.s.snapshot()['schedules'][0]);self.assertTrue(self.s.find(s['id'])['observed'])

if __name__=='__main__':unittest.main()
