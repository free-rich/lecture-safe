"""Per-job execution context and a FIFO dispatcher; no second Engine/state instance."""
import threading,json
from types import SimpleNamespace

def value(name):
    def get(self):
        context=getattr(self._local,'context',None)
        if context is None and name!='stop':
            context=next(iter(list(self._active.values())),None)
        return getattr(context or self._default_context,name)
    def put(self,v):setattr(getattr(self._local,'context',None) or self._default_context,name,v)
    return property(get,put)

class QueueRuntime:
    stop=value('stop');proc=value('proc');progress=value('progress');_clock=value('_clock')
    def _init_runtime(self):
        self._local=threading.local();self._frozen=False;self._watcher=None;self._active={};self._dispatch_running=False;self._run_ids=set()
        self._default_context=self._context(None)
    @staticmethod
    def _context(jid):return SimpleNamespace(id=jid,stop=threading.Event(),proc=None,progress={},_clock=None,job=None,thread=None,mixed=False)
    def _load_queue_settings(self):
        self.queue_db=self.root/'queue-settings.json'
        data=json.loads(self.queue_db.read_text(encoding='utf-8')) if self.queue_db.exists() else {}
        self.queue_automatic=data.get('automatic') is True;self.queue_paused=data.get('paused') is True;self.hold=data.get('hold') is True;self.hold_mode=data.get('hold_mode') if data.get('hold_mode') in ('suspend','after_file') else 'suspend';self.hold_reason=data.get('hold_reason') if isinstance(data.get('hold_reason'),str) else '';self.watch_apps=[a.lower() for a in data.get('watch_apps',[]) if isinstance(a,str)][:10] if isinstance(data.get('watch_apps'),list) else [];self.max_parallel=2 if data.get('parallel')==2 else 1
    def _save_queue_settings(self):
        from engine import atomic_json
        atomic_json(self.queue_db,{'automatic':self.queue_automatic,'parallel':self.max_parallel,'paused':self.queue_paused,'hold':self.hold,'hold_mode':self.hold_mode,'hold_reason':self.hold_reason,'watch_apps':self.watch_apps})
    def configure_queue(self,automatic=None,parallel=None):
        if automatic is not None and not isinstance(automatic,bool):raise ValueError('자동 처리 설정을 확인하세요.')
        if parallel is not None and (type(parallel) is not int or parallel not in (1,2)):raise ValueError('동시 작업 수는 1 또는 2입니다.')
        with self.lock:
            if parallel is not None:
                if parallel!=self.max_parallel:
                    for context in self._active.values():
                        context.mixed=True
                        if context.job:context.job['execution_parallelism']='mixed'
                        job=next(j for j in self.jobs if j['id']==context.id);job['execution_parallelism']='mixed'
                self.max_parallel=parallel
            if automatic is not None:
                self.queue_automatic=automatic;self.queue_paused=not automatic
                if not automatic:self._run_ids=set()
            self._save_queue_settings()
            if self.queue_automatic:
                self._default_context.stop.clear();self._ensure_dispatch()
            return self.queue_status()
    def allow_schedule_start(self):
        with self.lock:self.queue_paused=False;self._save_queue_settings()
    def queue_status(self):return {'automatic':self.queue_automatic,'parallel':self.max_parallel,'active':list(self._active),'hold':self.hold,'hold_mode':self.hold_mode,'hold_reason':self.hold_reason,'frozen':bool(self._frozen),'watch_apps':list(self.watch_apps)}
    def _procs(self):return [c.proc for c in list(self._active.values()) if c.proc and c.proc.poll() is None]
    def pause_all(self,mode='suspend',reason='사용자 일시정지'):
        """Whole-queue pause. suspend: freeze running encoders now. after_file: let the current files finish, start nothing new."""
        if mode not in ('suspend','after_file'):raise ValueError('일시정지 방식은 suspend 또는 after_file입니다.')
        from suspend import suspend_process
        with self.lock:
            self.hold=True;self.hold_mode=mode;self.hold_reason=str(reason)[:80];self._save_queue_settings()
            if mode=='suspend':
                self._frozen=True
                for p in self._procs():suspend_process(p.pid)
            return self.queue_status()
    def resume_all(self):
        from suspend import resume_process
        with self.lock:
            self.hold=False;self.hold_reason='';self._frozen=False;self._save_queue_settings()
            for p in self._procs():resume_process(p.pid)
            if self.queue_automatic or self._run_ids:self._ensure_dispatch()
            return self.queue_status()
    def set_watch_apps(self,apps):
        if not isinstance(apps,list) or len(apps)>10 or any(not isinstance(a,str) or not 0<len(a.strip())<80 for a in apps):raise ValueError('감시할 프로그램 이름 목록을 확인하세요.')
        with self.lock:
            self.watch_apps=[a.strip().lower() for a in apps];self._save_queue_settings()
            if self.watch_apps and not (self._watcher and self._watcher.is_alive()):
                self._watcher=threading.Thread(target=self._watch,daemon=True,name='queue-watch');self._watcher.start()
            return self.queue_status()
    def _watch(self,lister=None,interval=5):
        """Pause while a listed program (for example OBS) runs; resume only pauses this watcher made."""
        from suspend import running_names
        lister=lister or running_names;mine=False
        while True:
            with self.lock:apps=list(self.watch_apps)
            if not apps:return
            found=sorted(a for a in apps if a in lister())
            if found and not self.hold:
                self.pause_all('suspend','녹화 프로그램 실행 중: '+found[0]);mine=True
            elif not found and mine and self.hold:
                self.resume_all();mine=False
            elif not found:mine=False
            threading.Event().wait(interval)
    def _ensure_dispatch(self):
        # Caller holds Engine.lock. Idle dispatchers exit so scans/schedules remain usable.
        if self._dispatch_running:return
        self._default_context.stop.clear();self._dispatch_running=True
        self.worker=threading.Thread(target=self._dispatch,daemon=True,name='queue-dispatch');self.worker.start()
    def start(self,job_ids=None,automatic=None,resume_interrupted=True):
        with self.lock:
            if automatic is None and self._dispatch_running:raise ValueError('이미 실행 중입니다.')
            if resume_interrupted and any(c.stop.is_set() for c in self._active.values()):raise ValueError('중지 처리 완료 후 다시 시작하세요.')
            if automatic is not None:
                if not isinstance(automatic,bool):raise ValueError('자동 처리 설정을 확인하세요.')
                self.queue_automatic=automatic;self.queue_paused=not automatic;self._save_queue_settings()
            allowed=set(job_ids) if job_ids is not None else {j['id'] for j in self.jobs}
            for j in self.jobs:
                if j['id'] in allowed and j['id'] not in self._active and j['status'] in ('pending','interrupted'):
                    if not resume_interrupted and (j['status']=='interrupted' or j.get('user_paused')):continue
                    j.update(status='pending',user_paused=False)
            self._run_ids=allowed
            self._default_context.stop.clear();self.save();self._ensure_dispatch()
    def _dispatch(self):
        while True:
            with self.lock:
                allowed=None if self.queue_automatic else self._run_ids
                if not self._default_context.stop.is_set() and not self.hold:
                    for j in self.jobs:
                        if len(self._active)>=self.max_parallel:break
                        if j['status']!='pending' or j.get('user_paused') or j['id'] in self._active or (allowed is not None and j['id'] not in allowed):continue
                        context=self._context(j['id']);self._active[j['id']]=context
                        context.thread=threading.Thread(target=self._execute,args=(context,),daemon=True,name='encode-'+j['id'])
                        context.thread.start()
                if not self._active:
                    self._dispatch_running=False;return
            self._default_context.stop.wait(.05)
            if self._default_context.stop.is_set():
                # Event.wait would spin after stop; job workers still need time to reap FFmpeg.
                threading.Event().wait(.05)
    def _execute(self,context):
        self._local.context=context
        try:self._work([context.id])
        except Exception as exc:
            with self.lock:
                self._update_clock()
                job=context.job or next(j for j in self.jobs if j['id']==context.id)
                job.update(status='interrupted' if context.stop.is_set() else 'failed',error=str(exc))
                if context._clock:context._clock['entry'].update(status=job['status'])
                context._clock=None
                try:
                    with (self.root/(context.id+'.log')).open('a',encoding='utf-8') as log:log.write('\nRuntime error: '+repr(exc)+'\n')
                finally:self.save()
        finally:
            with self.lock:self._active.pop(context.id,None)
            del self._local.context
    def halt_job(self,jid):
        with self.lock:
            job=next((j for j in self.jobs if j['id']==jid),None)
            if job is None:raise ValueError('작업을 찾을 수 없습니다.')
            if job['status'] not in ('pending','interrupted','encoding','validating'):raise ValueError('중지할 수 없는 작업 상태입니다.')
            job['user_paused']=True;context=self._active.get(jid)
            if context:context.stop.set()
            process=context.proc if context else None
            self.save()
        if process:self.terminate(process)
    def resume_job(self,jid):
        with self.lock:
            job=next((j for j in self.jobs if j['id']==jid),None)
            if job is None or jid in self._active or job['status'] not in ('pending','interrupted'):raise ValueError('작업이 멈춘 뒤 재개하세요.')
            job.update(status='pending',user_paused=False)
            self._run_ids.add(jid);self.save();self._ensure_dispatch()
    def halt(self,disable_automatic=True):
        with self.lock:
            if disable_automatic:self.queue_automatic=False;self.queue_paused=True;self._save_queue_settings()
            self._run_ids=set();self._default_context.stop.set()
            processes=[self._default_context.proc]
            for context in self._active.values():context.stop.set();processes.append(context.proc)
        for process in processes:
            if process:self.terminate(process)
