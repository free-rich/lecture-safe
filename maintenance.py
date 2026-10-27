"""Confirmed local history reset. No input/output media deletion or worker stops."""
import re
from contextlib import ExitStack
from pathlib import Path
from engine import atomic_json


def check_idle(engine):
    if ((engine.worker and engine.worker.is_alive()) or
        (engine.proc and engine.proc.poll() is None) or
        (engine.tail_proc and engine.tail_proc.poll() is None) or
        engine.tail_batch.get('status')=='running' or
        engine.nvidia_check.get('status')=='checking' or
        any(c.get('status')=='checking' for c in engine.encoder_checks.values())):
        raise ValueError('인코딩·검증·분석이 끝난 뒤 새로 시작할 수 있습니다. 현재 작업은 중단하지 않았습니다.')


def reset_engine(engine):
    engine.jobs=[];engine.catalog=[];engine.candidates=[];engine.input_root=None
    engine.progress={};engine.message='';engine._clock=None;engine.time_history=[]
    engine.tail_checks={};engine.tail_batch={};engine.smart_cache={};engine.output_folders=set()
    engine.encoder_checks={};engine.nvidia_check={};engine._encoder_profiles=None
    engine.stop.clear();engine.tail_stop.clear()
    engine.queue_automatic=False;engine.queue_paused=False;engine.max_parallel=1
    engine._run_ids=set();engine._save_queue_settings()
    engine.completed.data={'sources':{},'jobs':[]};engine.completed.seen=set()
    for path,value in ((engine.completed.path,engine.completed.data),(engine.tail_db,{}),
                       (engine.smart_db,{}),(engine.output_db,[])):
        atomic_json(path,value)
    engine.save();engine.report()


def reset_application(engine,scheduler,verifier,busy,confirmed=False):
    if confirmed is not True:raise ValueError('모든 앱 기록을 비우고 새로 시작할지 확인하세요. 영상 파일은 유지됩니다.')
    if verifier is None:raise ValueError('재검사 서비스 상태를 확인할 수 없어 초기화하지 않았습니다.')
    if not busy.acquire(blocking=False):raise ValueError('분석 또는 스케줄 준비가 끝난 뒤 새로 시작하세요.')
    try:
        # Same order as verifier enqueue (verifier -> main engine); never stop workers.
        with ExitStack() as stack:
            for lock in (scheduler.lock,verifier.lock,engine.lock,verifier.engine.lock):stack.enter_context(lock)
            check_idle(engine);check_idle(verifier.engine)
            if scheduler.active or (verifier.thread and verifier.thread.is_alive()):
                raise ValueError('스케줄 준비 또는 재검사가 끝난 뒤 새로 시작하세요. 현재 작업은 유지합니다.')
            roots=(engine.root,verifier.root,verifier.engine.root)
            for root in roots:
                if root.is_symlink() or root.resolve()!=root.absolute():
                    raise ValueError('연결된 상태 폴더는 초기화할 수 없습니다.')
            protected=set()
            for job in engine.jobs+[c.get('job',{}) for c in verifier.checks.values()]:
                if job.get('output'):protected.add(Path(job['output']).resolve())
                protected.update(Path(r['path']).resolve() for r in job.get('sources',[]))
            protected.update(Path(r['path']).resolve() for r in engine.catalog if r.get('path'))
            # Only recognized app artifacts in the three exact state directories.
            artifacts=[]
            pattern=r'(?:[a-f0-9]{12}(?:\.log|\.ffconcat|-(?:source|result)\.png|-recheck\.log)|tail-[a-f0-9]{12}\.log(?:\.(?:freeze|silence\d+))?|nvidia-check\.log|scheduler-error\.log|shutdown-error\.txt)'
            for root in roots:
                for p in root.iterdir():
                    if re.fullmatch(pattern,p.name) and not p.is_symlink() and p.is_file() and p.resolve() not in protected:
                        artifacts.append(p)
            scheduler.data={'version':1,'paused':False,'schedules':[],'library':[],'ledger':{}}
            scheduler.pause_requested.clear();scheduler.tail_active=False
            verifier.checks={};verifier.save()
            reset_engine(engine);reset_engine(verifier.engine);scheduler.save()
            warnings=[]
            for p in artifacts:
                try:p.unlink(missing_ok=True)
                except OSError:warnings.append('사용 중인 로그 정리 보류: '+str(p))
            return {'reset':True,'cleanup_warnings':warnings}
    finally:busy.release()
