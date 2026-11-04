"""Durable local schedules. Watchers propose merges; only explicit ordered approval enqueues them."""
import sys
import copy
import hashlib
import json
import os
import re
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

import pathfit

EXTENSIONS = {'.mkv', '.mp4', '.mov', '.webm', '.flv', '.ts', '.m4v'}
OPTIONS = {'encoder', 'bitrate', 'crf', 'preset', 'prores_profile', 'audio_mode', 'gpu_index', 'name_template', 'cuts', 'strategy', 'smart_quality'}


def identity(path):
    Path(pathfit.fit_existing(path)).resolve(strict=True)
    p = pathfit.resolve(path)
    st = Path(pathfit.fit_existing(path)).stat()
    return {'path': str(p), 'size': st.st_size, 'mtime_ns': st.st_mtime_ns}


def key(row):
    return hashlib.sha256(json.dumps(row, sort_keys=True).encode()).hexdigest()


def date_of(path):
    match = re.search(r'(?<!\d)(20\d{2})[-_.]?(\d{2})[-_.]?(\d{2})(?!\d)', Path(path).stem)
    if match:
        try: return datetime(*map(int, match.groups())).date().isoformat()
        except ValueError: pass
    return None


class Scheduler:
    def __init__(self, engine, busy, clock=time.time):
        self.engine, self.busy, self.clock = engine, busy, clock
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.pause_requested = threading.Event()
        self.file = engine.root / 'schedules.json'
        self.data = json.loads(self.file.read_text(encoding='utf-8')) if self.file.exists() else {'version': 1, 'paused': False, 'schedules': [], 'ledger': {}}
        from automation import GroupLibrary
        self.library=GroupLibrary(self)
        self.active = None
        self.view = {}
        self.thread = None
        self.tail_active=False
        # A persisted enqueue claim is recovered from the queue before doing any work.
        ignored=set(self.data.get('ignored_job_ids',[]))
        for job in engine.jobs:
            if job['status']=='cancelled' or job['id'] in ignored:continue
            for fingerprint in job.get('schedule_origin', {}).get('files', []):
                self.data['ledger'][key(fingerprint)] = {'job_id':job['id'],'file':fingerprint}
        if self.data["paused"]:self.pause_requested.set()
        self.publish()

    def publish(self):
        self.view = copy.deepcopy({"paused": self.data["paused"], "active": self.active, "library": self.data.get("library",[]), "schedules": [{k: v for k, v in s.items() if k != "observed"} for s in self.data["schedules"]]})

    def save(self):
        tmp = self.file.with_suffix('.tmp')
        with tmp.open('w',encoding='utf-8') as f:
            json.dump(self.data,f,ensure_ascii=False,indent=2);f.flush();os.fsync(f.fileno())
        os.replace(tmp, self.file)
        self.publish()

    def snapshot(self):
        return copy.deepcopy(self.view)

    def find(self, sid):
        item=next((s for s in self.data['schedules'] if s['id']==sid),None)
        if item is None:raise ValueError('스케줄이 삭제되었거나 없습니다. 목록을 새로고침한 뒤 대상을 다시 선택하거나 새로 저장하세요.')
        return item

    def create(self, name='', folders=None, files=None, output='', options=None, mode='manual', at=None, auto_start=False, settle_seconds=120, custom_merge=False, group_ids=None, grouping='date', normalize=False, tail_policy='off', preserve_tree=True, run_now=False):
        if mode not in ('manual', 'once', 'watch'): raise ValueError('예약 유형을 선택하세요.')
        folders = [str(Path(p).expanduser().resolve(strict=True)) for p in (folders or [])]
        files = [(Path(pathfit.fit_existing(Path(p).expanduser())).resolve(strict=True), str(pathfit.resolve(Path(p).expanduser())))[1] for p in (files or [])]
        if custom_merge and (folders or len(files)<2): raise ValueError('순서 지정 병합 후보는 개별 파일 2개 이상만 지정하세요. 폴더 입력은 비우세요.')
        group_ids=list(dict.fromkeys(group_ids or []))
        for gid in group_ids:self.library.find(gid)
        members=[r['path'] for gid in group_ids for r in self.library.find(gid)['files']]
        if len(members)!=len(set(members)):raise ValueError('선택한 그룹'+'에 같은 파일이 중복됩니다. 그룹 선택을 정리하세요.')
        if grouping not in ('date','individual','folder'):raise ValueError('폴더 분류 기준을 확인하세요.')
        if tail_policy not in ('off','review','auto'):raise ValueError('끝부분 검사 규칙을 확인하세요.')
        if not folders and not files and not group_ids: raise ValueError('입력 폴더 또는 파일을 지정하세요.')
        if len(set(folders + files)) != len(folders + files): raise ValueError('입력 경로가 중복됩니다.')
        if any(not Path(p).is_dir() for p in folders) or any(not Path(p).is_file() or Path(p).suffix.lower() not in EXTENSIONS for p in files): raise ValueError('영상 파일/폴더 경로를 확인하세요.')
        if not str(output).strip(): raise ValueError('출력 폴더를 지정하세요.')
        out = pathfit.resolve(Path(output).expanduser())
        for p in folders + [str(Path(f).parent) for f in files]+[str(Path(r['path']).parent) for gid in group_ids for r in self.library.find(gid)['files']]:
            inp = Path(p)
            if inp == self.engine.root or inp.is_relative_to(self.engine.root) or self.engine.root.is_relative_to(inp): raise ValueError('실행 상태 폴더와 입력을 분리하세요.')
            self.engine.validate_output(out, inp)
        if any(Path(p).is_relative_to(out) for p in files+[r['path'] for gid in group_ids for r in self.library.find(gid)['files']]): raise ValueError('출력 폴더의 파일은 입력할 수 없습니다.')
        if not isinstance(options or {}, dict) or set(options or {}) - OPTIONS: raise ValueError('지원하지 않는 변환 설정입니다.')
        due = None
        if mode == 'once':
            due = datetime.fromisoformat(str(at)).timestamp()
            if due <= self.clock(): raise ValueError('미래의 예약 시각을 선택하세요.')
        settle = max(120, min(86400, int(settle_seconds)))
        with self.lock:
            sid = uuid.uuid4().hex[:12]
            s = dict(id=sid, name=(str(name).strip() or f'스케줄 {len(self.data["schedules"])+1}')[:120], folders=folders, files=files, output=str(out), options=copy.deepcopy(options or {}), mode=mode, group_ids=group_ids, grouping=grouping, normalize=normalize is True, tail_policy=tail_policy, preserve_tree=preserve_tree is True, custom_merge=custom_merge is True, at=due, auto_start=auto_start is True or run_now is True, settle_seconds=settle, enabled=True, requested=run_now is True, observed={}, groups=[], last_scan=0, message='저장됨 · 병합은 후보별 승인 필요', created=self.clock())
            self.engine.remember_output(out)
            if run_now and hasattr(self.engine,'allow_schedule_start'):self.engine.allow_schedule_start()
            self.data['schedules'].append(s)
            self.save()
            return copy.deepcopy(s)

    def action(self, action, sid=None, **data):
        if action=='new-work':return self.new_work(confirmed=data.get('confirmed'))
        if self.active and action!='pause':raise ValueError('스케줄 준비 중입니다. 완료 후 수정하세요. 실행 중인 영상은 유지합니다.')
        if action == "pause":
            if data.get("paused") is True:
                self.pause_requested.set()
                if self.tail_active:self.engine.stop_tail()
            else:self.pause_requested.clear()
        with self.lock:
            if action == 'pause':
                self.data['paused'] = data.get('paused') is True
            elif action.startswith('group-'):
                method={'group-save':self.library.save,'group-remove':self.library.remove,'group-split':self.library.split}.get(action)
                if not method:raise ValueError('알 수 없는 그룹 작업')
                return method(**data)
            else:
                s = self.find(sid)
                if action == 'update':
                    if self.active==sid:raise ValueError('스케줄 준비 중입니다. 완료 후 수정하세요.')
                    replacement=self.create(**data);fresh=self.find(replacement['id']);self.data['schedules'].remove(fresh)
                    keep={k:s[k] for k in ('id','created','groups','observed')}
                    s.update(fresh);s.update(keep)
                    for g in s['groups']:
                        if g['status'] in ('review','approved','failed','tail_review'):g.update(status='superseded',error='스케줄 수정됨 · 다음 준비에서 새 설정 사용')
                    s['message']='설정 수정됨 · 등록된 작업은 그대로 유지'
                elif action == 'approve-tail':
                    g=next(g for g in s['groups'] if g['id']==data['group'])
                    if g['status']!='tail_review' or data.get('approved') is not True:raise ValueError('유지 구간을 확인하고 승인하세요.')
                    from editing import apply_ranges
                    cuts=data.get('cuts',{})
                    apply_ranges([self.engine.probe(r['path']) for r in g['files']],cuts)
                    g.update(tail_cuts=cuts,tail_approved=True,status='approved')
                elif action == 'retry-group':
                    g=next(g for g in s['groups'] if g['id']==data['group'])
                    if g['status'] not in ('failed','review'):raise ValueError('실패/검토 후보만 수정할 수 있습니다.')
                    g.update(status='review',normalize=data.get('normalize',s.get('normalize',False)) is True);g.pop('error',None)
                elif action == 'reprocess':
                    if data.get('confirmed') is not True:raise ValueError('이전 파일을 다시 처리할지 확인하세요.')
                    active={j['id'] for j in self.engine.jobs if j['status'] in ('pending','encoding','validating','interrupted')}
                    for item in s.get('excluded',[]):
                        if item.get('job_id') in active:raise ValueError('아직 대기/진행 중인 같은 파일이 있습니다. 기존 작업을 먼저 확인하세요.')
                    excluded_keys={item['key'] for item in s.get('excluded',[])}
                    for item in s.get('excluded',[]):self.data['ledger'].pop(item['key'],None)
                    for g in s['groups']:
                        if any(key(r) in excluded_keys for r in g['files']) and not any(jid in active for jid in g.get('jobs',[])):g['status']='superseded'
                    s['requested']=True
                elif action == 'run':
                    s['requested'] = True;s['enabled'] = True
                    if s['auto_start'] and hasattr(self.engine,'allow_schedule_start'):self.engine.allow_schedule_start()
                elif action == 'toggle': s['enabled'] = data.get('enabled') is True
                elif action == 'cancel-pending':
                    self.cancel_pending(sid=sid)
                elif action == 'remove':
                    if self.active == sid: raise ValueError('스케줄 준비 중입니다. 완료 후 제거하세요.')
                    if data.get('cancel_pending') is True:self.cancel_pending(sid=sid)
                    self.data['schedules'].remove(s)
                elif action == 'approve':
                    g = next(g for g in s['groups'] if g['id'] == data.get('group'))
                    if g['status'] not in ('review','failed'): raise ValueError('검토 대기 후보만 승인할 수 있습니다.')
                    paths = data.get('paths', [])
                    if not paths or len(paths) != len(set(paths)) or not set(paths).issubset({r['path'] for r in g['files']}): raise ValueError('후보 내 파일을 중복 없이 선택하세요.')
                    merge = data.get('merge') is True
                    if merge and (len(paths) < 2 or data.get('approved') is not True): raise ValueError('2개 이상 선택하고 병합 순서를 승인하세요.')
                    chosen = {p: i for i, p in enumerate(paths)}
                    rest = [r for r in g['files'] if r['path'] not in chosen]
                    if rest:
                        s['groups'].append(dict(id=uuid.uuid4().hex[:12], label=g['label']+' · 남은 파일', files=rest, status='review'))
                    g.pop('error',None)
                    g.update(files=sorted([r for r in g['files'] if r['path'] in chosen], key=lambda r: chosen[r['path']]), merge=merge, normalize=data.get('normalize',s.get('normalize',False)) is True, status='approved')
                else: raise ValueError('알 수 없는 스케줄 작업')
            self.save()
            return {'ok': True}

    def new_work(self,confirmed=False):
        """Clear schedule workspace, never media, active workers or manual jobs."""
        if confirmed is not True:raise ValueError('이전 스케줄·자동화 그룹을 비우고 새 작업을 시작할지 확인하세요.')
        if not self.busy.acquire(blocking=False):raise ValueError('분석 또는 스케줄 준비가 끝난 뒤 새 작업을 시작하세요. 입력은 유지됩니다.')
        try:
            with self.lock,self.engine.lock:
                if self.active:raise ValueError('스케줄 준비 중입니다. 완료 후 새 작업을 시작하세요.')
                counts={'schedules':len(self.data['schedules']),'groups':len(self.data.get('library',[])),'cancelled':0}
                ignored=set(self.data.get('ignored_job_ids',[]))
                for job in self.engine.jobs:
                    if not job.get('schedule_origin'):continue
                    ignored.add(job['id'])
                    if job['status']=='pending':
                        job.update(status='cancelled',error='새 스케줄 작업 시작으로 미시작 작업 취소 · 영상 파일은 보존')
                        counts['cancelled']+=1
                # Keep origins for history/delivery observers, but do not recover
                # old claims after restart and hide files in a fresh schedule.
                self.data={'version':1,'paused':False,'schedules':[],'library':[],'ledger':{},'ignored_job_ids':sorted(ignored)}
                self.pause_requested.clear()
                if hasattr(self.engine,'save'):self.engine.save()
                self.save()
                return dict(ok=True,**counts)
        finally:self.busy.release()

    def cancel_pending(self,sid=None,library_id=None):
        """Cancel unstarted snapshots only. Active and completed media/jobs remain untouched."""
        with self.engine.lock:
            ids={g['id'] for s in self.data['schedules'] for g in s['groups'] if library_id and g.get('library_id')==library_id}
            cancelled=set()
            for j in self.engine.jobs:
                origin=j.get('schedule_origin',{})
                if j['status']=='pending' and ((sid and origin.get('schedule_id')==sid) or origin.get('group_id') in ids):
                    j.update(status='cancelled',error='사용자 요청으로 미시작 작업 취소 · 파일은 보존');cancelled.add(j['id'])
            self.data['ledger']={k:v for k,v in self.data['ledger'].items() if v.get('job_id') not in cancelled}
            if hasattr(self.engine,'save'):self.engine.save()
        return cancelled

    def paths(self, s):
        exclusions = {Path(s['output']), self.engine.root}
        exclusions.update(Path(p) for p in self.engine.output_folders)
        exclusions.update(Path(j['output']).parent for j in self.engine.jobs)
        def excluded(p): return any(p == e or p.is_relative_to(e) for e in exclusions)
        found = set()
        for folder in s['folders']:
            if not Path(folder).is_dir(): raise ValueError('입력 폴더를 찾을 수 없습니다: '+folder)
            def onerror(error): raise error
            for base, dirs, files in os.walk(folder, followlinks=False, onerror=onerror):
                dirs[:] = sorted(d for d in dirs if not excluded(pathfit.resolve(Path(base)/d)))
                for name in files:
                    p = pathfit.resolve(Path(base)/name)
                    if p.suffix.lower() in EXTENSIONS and not excluded(p): found.add(str(p))
        for name in s['files']:
            Path(pathfit.fit_existing(name)).resolve(strict=True)
            p = pathfit.resolve(name)
            if not excluded(p): found.add(str(p))
        def natural(p):return [int(x) if x.isdigit() else x.casefold() for x in re.split(r"(\d+)",p)]
        return sorted(found,key=natural)

    def plan(self, s):
        now = self.clock()
        old = s['observed']; observed = {}; fresh = []
        claimed = {key(r) for g in s['groups'] for r in g['files']}
        # Already queued across all schedules, including removed jobs, are never silently repeated.
        claimed={key(r) for g in s['groups'] if g['status']!='superseded' for r in g['files']}
        claimed.update(self.data['ledger'])
        excluded=[]
        library_paths={r['path'] for gid in s.get('group_ids',[]) for r in self.library.find(gid)['files']}
        for path in self.paths(s):
            if path in library_paths:continue
            try: row = identity(path)
            except OSError: continue
            k = key(row)
            previous = old.get(path)
            since = previous['since'] if previous and previous['fingerprint'] == row else now
            observed[path] = {'fingerprint': row, 'since': since}
            if k in claimed:
                if k in self.data['ledger']:excluded.append({'path':path,'key':k,'job_id':self.data['ledger'][k].get('job_id'),'reason':'이전 등록 기록'})
                continue
            if s['mode'] == 'watch' and (now-since < s['settle_seconds'] or now-row['mtime_ns']/1e9 < s['settle_seconds']): continue
            fresh.append(row)
        s['observed'] = observed
        s['excluded']=excluded
        for gid in s.get('group_ids',[]):
            definition=self.library.find(gid)
            try:fingerprints=[identity(r['path']) for r in definition['files']]
            except OSError as error:
                if not any(g.get('library_id')==gid and g.get('revision')==definition['revision'] and g['status']=='failed' for g in s['groups']):s['groups'].append(dict(id=uuid.uuid4().hex[:12],library_id=gid,revision=definition['revision'],label=definition['name'],files=copy.deepcopy(definition['files']),status='failed',error='원본 파일을 찾거나 읽을 수 없습니다: '+str(error),merge=definition['merge'],normalize=definition['normalize']))
                continue
            changed=fingerprints!=definition['files']
            if any(key(r) in self.data['ledger'] for r in fingerprints):
                for r in fingerprints:
                    if key(r) in self.data['ledger']:excluded.append({'path':r['path'],'key':key(r),'job_id':self.data['ledger'][key(r)].get('job_id'),'reason':'이전 등록 기록'})
                continue
            if any(g.get('library_id')==gid and g.get('revision')==definition['revision'] and g['status']!='superseded' for g in s['groups']):continue
            s['groups'].append(dict(id=uuid.uuid4().hex[:12],library_id=gid,revision=definition['revision'],label=definition['name'],files=copy.deepcopy(fingerprints),merge=definition['merge'],normalize=definition['normalize'],tail_policy=definition['tail_policy'],options=copy.deepcopy(definition['options']),output=definition.get('output',''),status='approved' if not changed and (not definition['merge'] or definition['approved']) else 'review',error='원본이 변경되어 다시 승인해야 합니다.' if changed else ''))
        buckets = {}
        for row in fresh:
            date = date_of(row['path'])
            from automation import chapter
            folder=str(Path(row['path']).parent);ch=chapter(row['path'])
            mode=s.get('grouping','date')
            label=(date+' · '+ch if date and ch else date) or row['path']
            bucket = ('custom', '사용자가 지정한 순서') if s.get('custom_merge') else (folder,folder if mode=='folder' else row['path'] if mode=='individual' else label)
            buckets.setdefault(bucket, []).append(row)
        for (_, date), rows in buckets.items():
            if s.get('custom_merge'):rows.sort(key=lambda r:s['files'].index(r['path']))
            # Wait for every same-day sibling to settle, not just the oldest segment.
            if s['mode'] == 'watch' and date_of(rows[0]['path']):
                siblings = [v for p, v in observed.items() if str(Path(p).parent) == str(Path(rows[0]['path']).parent) and date_of(p) == date]
                if any(now-v['since'] < s['settle_seconds'] or now-v['fingerprint']['mtime_ns']/1e9 < s['settle_seconds'] for v in siblings): continue
            same = [g for g in s['groups'] if g['label'] == date and any(str(Path(r['path']).parent) == str(Path(rows[0]['path']).parent) for r in g['files'])]
            # A late segment is always reviewed; never silently append to a completed lecture.
            review = s.get('custom_merge') or len(rows) > 1 or bool(same) or any(date_of(r['path']) == date and str(Path(r['path']).parent) == str(Path(rows[0]['path']).parent) for entry in self.data['ledger'].values() if isinstance(entry,dict) for r in [entry['file']])
            g = dict(id=uuid.uuid4().hex[:12], label=date if s.get('custom_merge') or date_of(rows[0]['path']) else '날짜 없음 · '+Path(rows[0]['path']).name, files=rows, status='review' if review else 'approved', merge=False, normalize=s.get('normalize',False), tail_policy=s.get('tail_policy','off'))
            s['groups'].append(g)
        s.update(last_scan=now, requested=False, message=f'새 파일 {len(fresh)}개 · 이전 등록 제외 {len(excluded)}개 · 병합 후보는 승인 필요')
        if s['mode'] == 'once': s['scanned_once'] = True
        self.save()

    def enqueue_group_retrying(self, s, g, attempts=4):
        """Share errors (EINVAL/EIO) come and go within seconds; retry before marking the group failed."""
        for attempt in range(attempts):
            try:
                return self.enqueue_group(s, g)
            except OSError as error:
                if error.errno not in (5, 22) or attempt == attempts - 1 or self.stop.is_set() or self.pause_requested.is_set():
                    raise
                pathfit.clear_cache()
                time.sleep(5 * (attempt + 1))

    def enqueue_group(self, s, g):
        rows = g['files']
        if any(identity(r['path']) != r for r in rows): raise ValueError('후보 생성 후 파일이 변경되었습니다. 새 스케줄에서 다시 확인하세요.')
        if any(key(r) in self.data['ledger'] for r in rows):
            g.update(status='skipped', error='이미 다른 작업에 등록된 파일입니다.'); self.save(); return []
        engine = self.engine
        jobs = []
        with engine.lock:
            old = (getattr(engine, 'input_root', None), engine.catalog, engine.candidates, engine.message)
            try:
                engine.input_root = Path(rows[0]['path']).parent
                engine.catalog = [engine.probe(r['path']) for r in rows]
                options=copy.deepcopy(s['options']);options.update(g.get('options',{}))
                paths={r['path'] for r in rows}
                options['cuts']={p:c for p,c in options.get('cuts',{}).items() if p in paths}
                policy=g.get('tail_policy',s.get('tail_policy','off'))
                if policy!='off' and not g.get('tail_approved'):
                    self.tail_active=True
                    try:result=engine.analyze_tails([r['path'] for r in rows],auto_apply=policy=='auto')
                    finally:self.tail_active=False
                    if result['status']!='done' or result.get('failed'):raise ValueError('끝부분 검사 중지/실패 · 후보에서 재시도하세요.')
                    if policy=='review' and (result.get('cuts') or result.get('review')) or result.get('review'):
                        proposed=copy.deepcopy(result.get('cuts',{}))
                        for row in engine.catalog:
                            end=getattr(engine,'tail_checks',{}).get(row['path'],{}).get('suggested_end')
                            if end is not None:proposed.setdefault(row['path'],{'start':0,'end':end,'approved':False})
                        proposed.update(options['cuts'])
                        g.update(status='tail_review',tail_cuts=proposed,tail_message='검사 후보를 확인하고 남길 구간을 승인하세요. 단일 신호는 자동으로 자르지 않습니다.',tail_durations={r['path']:r['duration'] for r in engine.catalog})
                        self.save();return []
                    g['tail_cuts']=result.get('cuts',{});g['tail_approved']=True
                cuts=copy.deepcopy(g.get('tail_cuts',{}));cuts.update(options['cuts']);options['cuts']=cuts
                check = getattr(engine, 'is_portrait', None)
                portrait = {r['path'] for r, info in zip(rows, engine.catalog) if check and check(info)}
                if portrait:
                    g['portrait'] = sorted(portrait)
                    if '세로영상' not in g['label']:g['label'] += ' · 세로영상 ' + str(len(portrait)) + '개 · 복사'
                    self.save()
                landscape = [r for r in rows if r['path'] not in portrait]
                if g.get('merge'):batches = ([landscape] if landscape else []) + [[r] for r in rows if r['path'] in portrait]
                else:batches = [[r] for r in rows]
                for i, batch in enumerate(batches):
                    # Partial successful batches remain durable if a later file fails.
                    if any(key(r) in self.data['ledger'] for r in batch): continue
                    origin = {'schedule_id': s['id'], 'schedule_name': s['name'], 'group_id': g['id'], 'files': batch}
                    batch_options=copy.deepcopy(options);batch_paths={r['path'] for r in batch}
                    is_portrait=bool(batch_paths & portrait)
                    if is_portrait:
                        # Upright phone video: keep the original streams (no re-encode), never merged.
                        for k in ('crf','bitrate','preset','sample'):batch_options.pop(k,None)
                        batch_options.update(encoder='hevc_videotoolbox' if sys.platform=='darwin' else 'hevc_nvenc',strategy='copy',audio_mode='preserve')
                        origin['portrait']=True
                    batch_options['cuts']={p:c for p,c in cuts.items() if p in batch_paths}
                    output=Path(g.get('output') or s['output'])
                    if s.get('preserve_tree') and s['folders'] and not g.get('output'):
                        for root in s['folders']:
                            if Path(batch[0]['path']).parent.is_relative_to(Path(root)):
                                if len(s['folders'])>1:output=output/Path(root).name
                                output=output/Path(batch[0]['path']).parent.relative_to(Path(root));break
                    j = engine.enqueue(paths=[r['path'] for r in batch], output=str(output), approved=g.get('merge') is True and not is_portrait and len(batch)>1, normalize=g.get('normalize') is True and len(batch)>1 and not is_portrait, name_index=i+1, schedule_origin=origin, **batch_options)
                    jobs.append(j['id'])
                    for r in batch: self.data['ledger'][key(r)] = {'job_id':j['id'],'file':r}
                    g.setdefault('jobs', []).append(j['id']); self.save()
                g['status'] = 'queued'; self.save()
            finally:
                engine.input_root, engine.catalog, engine.candidates, engine.message = old
        return jobs

    def tick(self):
        with self.lock:
            if self.pause_requested.is_set() or self.data['paused'] or (self.engine.worker and self.engine.worker.is_alive()) or not self.busy.acquire(blocking=False): return
            try:
                if self.engine.worker and self.engine.worker.is_alive(): return
                now = self.clock()
                for s in self.data['schedules']:
                    if self.stop.is_set() or self.pause_requested.is_set():break
                    if not s['enabled']: continue
                    self.active = s['id']; self.publish()
                    try:
                        due = s['requested'] or (s['mode'] == 'watch' and now-s['last_scan'] >= 30) or (s['mode'] == 'once' and not s.get('scanned_once') and now >= s['at'])
                        if due: self.plan(s)
                        ids = []
                        for g in s['groups']:
                            if self.stop.is_set() or self.pause_requested.is_set():break
                            if g['status'] == 'approved':
                                try:
                                    ids.extend(self.enqueue_group_retrying(s, g))
                                    if ids and s['auto_start'] and len(ids)>=getattr(self.engine,'max_parallel',1):break
                                except Exception as e:
                                    # Tail check refused because an encode just started: not a real failure, retry next idle tick.
                                    if str(e)=='인코딩 완료 후 검사하세요.':g.update(status='approved');g.pop('error',None)
                                    else:g.update(status='failed', error=str(e))
                                    self.save()
                        # Resume only never-started scheduled jobs. User-interrupted jobs require manual resume.
                        if s['auto_start'] and not getattr(self.engine,'queue_paused',False) and not self.pause_requested.is_set() and not self.stop.is_set():
                            ids = [j['id'] for j in self.engine.jobs if j.get('schedule_origin', {}).get('schedule_id') == s['id'] and j['status'] == 'pending']
                            if ids: self.engine.start(automatic=True,resume_interrupted=False); break
                    except Exception as e:
                        s.update(message='실패: '+str(e), requested=False, last_scan=now)
                        if s['mode'] == 'once': s['scanned_once'] = True
                        self.save()
            finally:
                self.active = None
                self.publish()
                self.busy.release()

    def start(self):
        def loop():
            while not self.stop.is_set():
                try: self.tick()
                except Exception:  # Preserve the service; retain diagnostics without touching an encoder.
                    import traceback
                    (self.engine.root/'scheduler-error.log').write_text(traceback.format_exc(), encoding='utf-8')
                self.stop.wait(2)
        self.thread = threading.Thread(target=loop, daemon=True)
        self.thread.start()
