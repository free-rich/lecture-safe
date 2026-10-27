import copy
import threading
import unittest
from pathlib import Path
from scheduling import Scheduler
import test_scheduling as fixtures

class NewScheduleWork(unittest.TestCase):
 setUp=fixtures.SchedulingTests.setUp
 file=fixtures.SchedulingTests.file
 create=fixtures.SchedulingTests.create
 def test_confirmation_required_preserves_everything(self):
  self.file('a.mkv');self.create();before=copy.deepcopy(self.s.data)
  with self.assertRaises(ValueError):self.s.action('new-work')
  self.assertEqual(self.s.data,before)
 def test_reset_removes_workspace_cancels_only_scheduled_pending_and_preserves_media(self):
  a=self.file('a.mkv');g=self.s.library.save(name='saved',files=[a],merge=False);self.s.create(group_ids=[g['id']],output=str(self.folder/'output'))
  self.e.jobs=[{'id':'pending','status':'pending','schedule_origin':{'schedule_id':'old'}},{'id':'active','status':'encoding','schedule_origin':{'schedule_id':'old'}},{'id':'done','status':'done','schedule_origin':{'schedule_id':'old'}},{'id':'manual','status':'pending'}]
  worker=object();self.e.worker=worker;output=self.folder/'result.mkv';output.write_bytes(b'final result');before=Path(a).read_bytes()
  result=self.s.action('new-work',confirmed=True)
  self.assertEqual((result['schedules'],result['groups'],result['cancelled']),(1,1,1))
  self.assertEqual([j['status'] for j in self.e.jobs],['cancelled','encoding','done','pending']);self.assertIs(self.e.worker,worker)
  self.assertEqual(Path(a).read_bytes(),before);self.assertEqual(output.read_bytes(),b'final result')
  self.assertEqual(self.s.data['schedules'],[]);self.assertEqual(self.s.data['library'],[]);self.assertEqual(self.s.data['ledger'],{})
  self.assertIn('schedule_origin',self.e.jobs[2])
 def test_restart_does_not_resurrect_old_claims_and_new_schedule_accepts_same_input(self):
  a=self.file('a.mkv');self.e.jobs=[{'id':'old','status':'done','output':str(self.base/'out'/'old.mkv'),'schedule_origin':{'files':[__import__('scheduling').identity(a)]}}]
  self.s.action('new-work',confirmed=True);restored=Scheduler(self.e,self.busy,clock=lambda:self.now)
  self.assertEqual(restored.data['ledger'],{});self.s=restored;sc=self.create(files=[a],folders=[]);self.s.action('run',sc['id']);self.s.tick()
  self.assertEqual(len(self.e.jobs),2);self.assertEqual(self.e.jobs[-1]['status'],'pending')
 def test_busy_rejection_does_not_clear_workspace(self):
  self.file('a.mkv');self.create();before=copy.deepcopy(self.s.data);self.busy.acquire()
  try:
   with self.assertRaises(ValueError):self.s.action('new-work',confirmed=True)
   self.assertEqual(before,self.s.data)
  finally:self.busy.release()
 def test_preparation_rejection_does_not_clear_workspace(self):
  self.file('a.mkv');self.create();before=copy.deepcopy(self.s.data);self.s.active='preparing'
  with self.assertRaises(ValueError):self.s.action('new-work',confirmed=True)
  self.assertEqual(self.s.data,before);self.assertFalse(self.busy.locked())
 def test_current_generation_claims_still_recover_after_fresh_work(self):
  a=self.file('a.mkv');self.s.action('new-work',confirmed=True);self.e.jobs=[{'id':'new','status':'done','schedule_origin':{'files':[__import__('scheduling').identity(a)]}}]
  restored=Scheduler(self.e,self.busy,clock=lambda:self.now);self.assertTrue(restored.data['ledger'])
