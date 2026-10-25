import hashlib,os,shutil,subprocess,tempfile,time,unittest
from pathlib import Path
from engine import Engine
FF=os.environ.get('FFMPEG','ffmpeg');FP=os.environ.get('FFPROBE','ffprobe')
class ConcurrentQueue(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.base=Path(cls.tmp.name).resolve();cls.inputs=cls.base/'input';cls.inputs.mkdir()
        cls.a=cls.inputs/'part1.mkv';cls.b=cls.inputs/'part2.mkv'
        subprocess.run([FF,'-v','error','-f','lavfi','-i','testsrc2=size=320x180:rate=24','-f','lavfi','-i','sine=frequency=440:sample_rate=48000','-t','6','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac',str(cls.a)],check=True)
        shutil.copyfile(cls.a,cls.b);cls.hashes=[hashlib.sha256(p.read_bytes()).hexdigest() for p in (cls.a,cls.b)]
    @classmethod
    def tearDownClass(cls):
        assert [hashlib.sha256(p.read_bytes()).hexdigest() for p in (cls.a,cls.b)]==cls.hashes;cls.tmp.cleanup()
    def setUp(self):
        self.area=self.base/self._testMethodName;self.e=Engine(self.area/'state',FF,FP);self.e.scan(self.inputs)
    def tearDown(self):
        self.e.halt()
        if self.e.worker:self.e.worker.join(15)
    def add(self,path=None):return self.e.enqueue([str(path or self.a)],self.area/'out',encoder='libx264',preset='ultrafast',strategy='manual')
    def wait(self,predicate,seconds=20):
        end=time.monotonic()+seconds
        while time.monotonic()<end:
            if predicate():return
            time.sleep(.03)
        self.fail(str([(j['status'],j.get('error')) for j in self.e.jobs]))
    def realtime(self):
        original=self.e.command
        def command(j,part):
            cmd=original(j,part);i=cmd.index('-i');return cmd[:i]+['-re']+cmd[i:]
        self.e.command=command;return original
    def test_two_real_processes_append_stop_one_and_explicit_resume(self):
        a=self.add();b=self.add(self.b);original=self.realtime();self.e.configure_queue(parallel=2);self.e.start(automatic=True)
        self.wait(lambda:len(self.e._active)==2 and all(c.proc is not None for c in list(self.e._active.values())))
        contexts=list(self.e._active.values());self.assertNotEqual(contexts[0].proc.pid,contexts[1].proc.pid)
        state=self.e.snapshot();self.assertEqual(set(state['active_progress']),{a['id'],b['id']})
        self.e.halt_job(a['id']);self.wait(lambda:a['status']=='interrupted' and a['id'] not in self.e._active)
        self.assertTrue(b['id'] in self.e._active);self.assertTrue(a['user_paused'])
        c=self.add();self.wait(lambda:c['status']=='encoding');self.assertEqual(a['attempts'],1)
        self.wait(lambda:b['status']=='done' and c['status']=='done')
        self.e.command=original;self.e.resume_job(a['id']);self.wait(lambda:a['status']=='done')
        self.assertEqual(a['attempts'],2);self.assertEqual({j['verified'] for j in self.e.jobs},{'duration+streams+full_decode'})
        self.assertEqual(len({j['output'] for j in self.e.jobs}),3)
        self.assertEqual(len(self.e.time_history),4)
        self.assertEqual({r['job_id'] for r in self.e.time_history},{a['id'],b['id'],c['id']})
        self.e.configure_queue(automatic=False);d=self.add();e=self.add(self.b)
        state=self.e.snapshot();rows=[j for j in state['jobs'] if j['id'] in (d['id'],e['id'])]
        self.assertTrue(state['timing_summary']['known'])
        self.assertAlmostEqual(state['timing_summary']['wall_remaining_seconds'],max(j['timing']['remaining_seconds'] for j in rows))
    def test_global_stop_reaps_both_and_leaves_waiting_job(self):
        jobs=[self.add(),self.add(self.b),self.add()];self.realtime();self.e.configure_queue(parallel=2);self.e.start(automatic=True)
        self.wait(lambda:len(self.e._active)==2 and all(c.proc is not None for c in list(self.e._active.values())))
        processes=[c.proc for c in self.e._active.values()];self.e.halt();self.e.worker.join(15)
        self.assertFalse(self.e.worker.is_alive());self.assertTrue(all(p.poll() is not None for p in processes))
        self.assertEqual([j['status'] for j in jobs],['interrupted','interrupted','pending']);self.assertFalse(self.e.queue_automatic)
    def test_failed_job_does_not_block_other_slot(self):
        a=self.add();b=self.add(self.b);a['sources'][0]['mtime_ns']-=1
        self.e.configure_queue(parallel=2);self.e.start(automatic=True);self.e.worker.join(20)
        self.assertEqual(a['status'],'failed');self.assertEqual(b['status'],'done',b.get('error'))
    def test_automatic_pending_pause_and_persisted_settings(self):
        a=self.add();self.e.halt_job(a['id']);self.e.configure_queue(automatic=True,parallel=2)
        self.e.worker.join(5);self.assertEqual(a['status'],'pending');self.assertTrue(a['user_paused'])
        other=Engine(self.e.root,FF,FP);self.assertTrue(other.queue_automatic);self.assertEqual(other.max_parallel,2);self.assertTrue(other.jobs[0]['user_paused'])
        with self.assertRaises(ValueError):self.e.configure_queue(parallel=3)
        with self.assertRaises(ValueError):self.e.configure_queue(parallel=True)
        with self.assertRaises(ValueError):self.e.configure_queue(automatic='yes')

import threading
from queue_runtime import QueueRuntime
class GateQueue(QueueRuntime):
    def __init__(self,root):
        self.root=root;self.lock=threading.RLock();self.worker=None;self.jobs=[];self.gates={};self._init_runtime();self._load_queue_settings()
    def save(self):pass
    def _update_clock(self):pass
    def add(self,jid):
        with self.lock:
            job={'id':jid,'status':'pending'};self.jobs.append(job);self.gates[jid]=threading.Event()
            if self.queue_automatic:self._ensure_dispatch()
        return job
    def _work(self,ids):
        job=next(j for j in self.jobs if j['id']==ids[0]);job['status']='encoding'
        while not self.gates[job['id']].wait(.01):
            if self.stop.is_set():break
        job['status']='interrupted' if self.stop.is_set() else 'done'
class Dispatcher(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.e=GateQueue(Path(self.tmp.name))
    def tearDown(self):
        self.e.halt()
        if self.e.worker:self.e.worker.join(3)
        self.tmp.cleanup()
    def wait(self,predicate):
        end=time.monotonic()+3
        while time.monotonic()<end:
            if predicate():return
            time.sleep(.01)
        self.fail(str(self.e.jobs))
    def test_auto_off_finishes_current_and_on_resumes_fifo(self):
        a=self.e.add('a');b=self.e.add('b');self.e.configure_queue(automatic=True)
        self.wait(lambda:a['status']=='encoding');self.e.configure_queue(automatic=False)
        self.assertEqual(a['status'],'encoding');self.e.gates['a'].set();self.e.worker.join(3)
        self.assertEqual(a['status'],'done');self.assertEqual(b['status'],'pending')
        self.e.configure_queue(automatic=True);self.wait(lambda:b['status']=='encoding')
    def test_idle_auto_wakes_for_new_jobs(self):
        self.e.configure_queue(automatic=True);self.e.worker.join(3)
        a=self.e.add('late');self.wait(lambda:a['status']=='encoding')
        self.e.gates['late'].set();self.e.worker.join(3);self.assertEqual(a['status'],'done')
    def test_reduce_slots_does_not_stop_active_or_exceed_new_limit(self):
        a=self.e.add('a');b=self.e.add('b');c=self.e.add('c');self.e.configure_queue(automatic=True,parallel=2)
        self.wait(lambda:a['status']=='encoding' and b['status']=='encoding')
        self.e.configure_queue(parallel=1);self.e.gates['a'].set();self.wait(lambda:a['status']=='done')
        self.assertEqual(b['status'],'encoding');self.assertEqual(c['status'],'pending')
        self.e.gates['b'].set();self.wait(lambda:c['status']=='encoding');self.assertEqual(len(self.e._active),1)
    def test_legacy_snapshot_does_not_take_new_jobs_without_auto(self):
        a=self.e.add('a');self.e.start();self.wait(lambda:a['status']=='encoding');b=self.e.add('b')
        self.e.gates['a'].set();self.e.worker.join(3);self.assertEqual(b['status'],'pending')

    def test_unexpected_worker_failure_releases_slot_and_keeps_dispatching(self):
        a=self.e.add('a');b=self.e.add('b');original=self.e._work
        def work(ids):
            if ids==['a']:raise RuntimeError('injected worker failure')
            original(ids)
        self.e._work=work;self.e.configure_queue(automatic=True)
        self.wait(lambda:a['status']=='failed' and b['status']=='encoding')
        self.assertIn('injected',a['error'])

    def test_reenable_during_global_stop_does_not_lose_waiting_work(self):
        a=self.e.add('a');b=self.e.add('b');stopping=threading.Event();finish=threading.Event();original=self.e._work
        def work(ids):
            if ids!=['a']:return original(ids)
            a['status']='encoding';self.e.stop.wait(3);stopping.set();finish.wait(3);a['status']='interrupted'
        self.e._work=work;self.e.configure_queue(automatic=True)
        self.wait(lambda:a['status']=='encoding');self.e.halt();self.assertTrue(stopping.wait(2))
        with self.assertRaises(ValueError):self.e.start(automatic=True)
        self.e.configure_queue(automatic=True);finish.set();self.wait(lambda:b['status']=='encoding')

    def test_retry_wakes_an_idle_automatic_queue(self):
        a=self.e.add('a');original=self.e._work;attempts=[]
        def work(ids):
            attempts.append(ids[0])
            if len(attempts)==1:raise RuntimeError('transient failure')
            original(ids)
        self.e._work=work;self.e.configure_queue(automatic=True)
        self.wait(lambda:a['status']=='failed');self.e.worker.join(3)
        Engine.retry(self.e,'a');self.wait(lambda:a['status']=='encoding')
        self.assertEqual(len(attempts),2)
