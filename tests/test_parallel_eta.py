import unittest
from timing import parallel_schedule
class ParallelETA(unittest.TestCase):
    def job(self,jid,seconds,status='pending',**kw):return dict(id=jid,status=status,timing={} if seconds is None else {'remaining_seconds':seconds},**kw)
    def test_fifo_two_slots_uses_measured_durations(self):
        p=parallel_schedule([self.job('a',10),self.job('b',6),self.job('c',8)],2)
        self.assertTrue(p['known']);self.assertEqual(p['seconds'],14)
        self.assertEqual(p['jobs']['c'],{'wait_seconds':6,'queue_finish_seconds':14})
    def test_active_progress_and_paused_exclusion(self):
        p=parallel_schedule([self.job('a',4,'encoding'),self.job('b',10,'validating'),self.job('pause',None,user_paused=True),self.job('crash',None,'interrupted'),self.job('c',3)],2,resume_interrupted=False)
        self.assertEqual(p['seconds'],10);self.assertEqual(p['jobs']['c']['wait_seconds'],4)
    def test_slot_reduction_waits_for_both_existing_workers(self):
        p=parallel_schedule([self.job('a',4,'encoding'),self.job('b',10,'validating'),self.job('c',3)],1)
        self.assertEqual(p['seconds'],13);self.assertEqual(p['jobs']['c']['wait_seconds'],10)
    def test_unknown_work_does_not_get_invented_wall_time(self):
        p=parallel_schedule([self.job('a',None,'encoding'),self.job('b',10)],2)
        self.assertFalse(p['known']);self.assertEqual(p['jobs'],{})
    def test_empty_and_zero_length(self):
        self.assertEqual(parallel_schedule([],2)['seconds'],0)
        self.assertEqual(parallel_schedule([self.job('a',0),self.job('b',2),self.job('c',3)],2)['seconds'],3)
