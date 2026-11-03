import os,sys,tempfile,time,unittest
from pathlib import Path
from engine import Engine
from tests.test_queue_runtime import FF,FP

HANG="import sys,time;print('out_time_us=1000',flush=True);time.sleep(60)"
SLOW="import sys,time\nfor i in range(6):\n print('out_time_us=%d'%(i*1000),flush=True);time.sleep(.2)"


class StallWatchdog(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.e=Engine(Path(self.tmp.name)/'state',FF,FP);self.log=Path(self.tmp.name)/'x.log'
        os.environ['LECTURE_SAFE_STALL_SECONDS']='1'
    def tearDown(self):
        os.environ.pop('LECTURE_SAFE_STALL_SECONDS',None);self.tmp.cleanup()
    def test_silent_process_is_terminated_and_reported(self):
        t=time.monotonic()
        with self.assertRaises(RuntimeError) as c:self.e.run_process([sys.executable,'-c',HANG],self.log,total=10)
        self.assertLess(time.monotonic()-t,15);self.assertIn('정체',str(c.exception));self.assertIn('STALL',self.log.read_text(encoding='utf-8'))
    def test_process_that_keeps_reporting_is_left_alone(self):
        values=self.e.run_process([sys.executable,'-c',SLOW],self.log,total=10);self.assertEqual(values['out_time_us'],'5000')
    def test_zero_turns_the_watchdog_off(self):
        os.environ['LECTURE_SAFE_STALL_SECONDS']='0';self.assertGreater(Engine.stall_seconds(),1e9)


if __name__=='__main__':unittest.main()
