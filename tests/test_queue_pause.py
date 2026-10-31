import os,shutil,subprocess,sys,tempfile,time,unittest
from pathlib import Path
from engine import Engine
from tests.test_queue_runtime import ConcurrentQueue as Base,FF,FP


def state(pid):
    try:return Path(f'/proc/{pid}/stat').read_text().rsplit(')',1)[1].split()[0]
    except OSError:return None


@unittest.skipUnless(sys.platform.startswith('linux'),'process state is read from /proc; Windows/macOS need a device test')
class WholeQueuePause(Base):
    def test_suspend_freezes_encoder_then_resume_finishes(self):
        a=self.add();self.realtime();self.e.start(automatic=True)
        self.wait(lambda:a['status']=='encoding' and self.e.proc is not None)
        pid=self.e.proc.pid;self.e.pause_all('suspend','녹화')
        self.wait(lambda:state(pid)=='T');self.assertTrue(self.e.queue_status()['hold'])
        time.sleep(.5);self.assertEqual(a['status'],'encoding');self.assertEqual(state(pid),'T')
        self.e.resume_all();self.wait(lambda:state(pid)!='T')
        self.wait(lambda:a['status']=='done',40);self.assertEqual(a['verified'],'duration+streams+full_decode');self.assertEqual(a['attempts'],1)
    def test_after_file_lets_current_finish_but_starts_nothing_new(self):
        a=self.add();b=self.add(self.b);self.realtime();self.e.start(automatic=True)
        self.wait(lambda:a['status']=='encoding');self.e.pause_all('after_file')
        self.wait(lambda:a['status']=='done',40);time.sleep(.6)
        self.assertEqual(b['status'],'pending');self.assertFalse(self.e._active)
        self.e.resume_all();self.wait(lambda:b['status']=='done',40)
    def test_stop_while_frozen_still_terminates(self):
        a=self.add();self.realtime();self.e.start(automatic=True)
        self.wait(lambda:a['status']=='encoding' and self.e.proc is not None);pid=self.e.proc.pid
        self.e.pause_all('suspend');self.wait(lambda:state(pid)=='T');self.e.halt()
        self.wait(lambda:state(pid) is None or state(pid)=='Z');self.wait(lambda:a['status']=='interrupted')
    def test_new_process_in_frozen_queue_starts_frozen(self):
        a=self.add();self.realtime();self.e.pause_all('suspend');self.e.start(automatic=True);time.sleep(.5)
        self.assertEqual(a['status'],'pending');self.e.resume_all();self.wait(lambda:a['status']=='done',40)
    def test_watcher_pauses_and_resumes_by_program_name(self):
        present=[False];a=self.add();self.realtime();self.e.start(automatic=True)
        self.wait(lambda:a['status']=='encoding' and self.e.proc is not None);pid=self.e.proc.pid
        self.e.set_watch_apps(['obs64.exe'])
        import threading
        t=threading.Thread(target=self.e._watch,kwargs=dict(lister=lambda:{'obs64.exe'} if present[0] else set(),interval=.05),daemon=True);t.start()
        present[0]=True;self.wait(lambda:state(pid)=='T');self.assertIn('obs64.exe',self.e.queue_status()['hold_reason'])
        present[0]=False;self.wait(lambda:self.e.queue_status()['hold'] is False);self.wait(lambda:a['status']=='done',40)
        self.e.watch_apps=[]
    def test_invalid_arguments(self):
        with self.assertRaises(ValueError):self.e.pause_all('kill')
        with self.assertRaises(ValueError):self.e.set_watch_apps('obs')


if __name__=='__main__':unittest.main()
