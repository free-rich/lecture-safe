"""Durable local schedules. Watchers propose merges; only explicit ordered approval enqueues them."""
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

EXTENSIONS = {'.mkv', '.mp4', '.mov', '.webm', '.flv', '.ts', '.m4v'}
OPTIONS = {'encoder', 'bitrate', 'crf', 'preset', 'prores_profile', 'audio_mode', 'gpu_index', 'name_template', 'cuts', 'strategy', 'smart_quality'}


def identity(path):
    p = Path(path).resolve(strict=True)
    st = p.stat()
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
        self.active = None
        self.view = {}
        self.thread = None
        # A persisted enqueue claim is recovered from the queue before doing any work.
        for job in engine.jobs:
            for fingerprint in job.get('schedule_origin', {}).get('files', []):
                self.data['ledger'][key(fingerprint)] = {'job_id':job['id'],'file':fingerprint}
        if self.data["paused"]:self.pause_requested.set()
        self.publish()

    def publish(self):
        self.view = copy.deepcopy({"paused": self.data["paused"], "active": self.active, "schedules": [{k: v for k, v in s.items() if k != "observed"} for s in self.data["schedules"]]})

    def save(self):
        tmp = self.file.with_suffix('.tmp')
        with tmp.open('w',encoding='utf-8') as f:
            json.dump(self.data,f,ensure_ascii=False,indent=2);f.flush();os.fsync(f.fileno())
        os.replace(tmp, self.file)
        self.publish()

    def snapshot(self):
        return copy.deepcopy(self.view)

    def find(self, sid):
        return next(s for s in self.data['schedules'] if s['id'] == sid)

    def create(self, name='', folders=None, files=None, output='', options=None, mode='manual', at=None, auto_start=False, settle_seconds=120, custom_merge=False):
        if mode not in ('manual', 'once', 'watch'): raise ValueError('예약 유형을 선택하세요.')
        folders = [str(Path(p).expanduser().resolve(strict=True)) for p in (folders or [])]
        files = [str(Path(p).expanduser().resolve(strict=True)) for p in (files or [])]
        if custom_merge and (folders or len(files)<2): raise ValueError('순서 지정 병합 후보는 개별 파일 2개 이상만 지정하세요. 폴더 입력은 비우세요.')
        if not folders and not files: raise ValueError('입력 폴더 또는 파일을 지정하세요.')
        if len(set(folders + files)) != len(folders + files): raise ValueError('입력 경로가 중복됩니다.')
        if any(not Path(p).is_dir() for p in folders) or any(not Path(p).is_file() or Path(p).suffix.lower() not in EXTENSIONS for p in files): raise ValueError('영상 파일/폴더 경로를 확인하세요.')
        if not str(output).strip(): raise ValueError('출력 폴더를 지정하세요.')
        out = Path(output).expanduser().resolve()
        for p in folders + [str(Path(f).parent) for f in files]:
            inp = Path(p)
            if inp == self.engine.root or inp.is_relative_to(self.engine.root) or self.engine.root.is_relative_to(inp): raise ValueError('실행 상태 폴더와 입력을 분리하세요.')
            self.engine.validate_output(out, inp)
        if any(Path(p).is_relative_to(out) for p in files): raise ValueError('출력 폴더의 파일은 입력할 수 없습니다.')
        if not isinstance(options or {}, dict) or set(options or {}) - OPTIONS: raise ValueError('지원하지 않는 변환 설정입니다.')
        due = None
        if mode == 'once':
            due = datetime.fromisoformat(str(at)).timestamp()
            if due <= self.clock(): raise ValueError('미래의 예약 시각을 선택하세요.')
        settle = max(120, min(86400, int(settle_seconds)))
        with self.lock:
            sid = uuid.uuid4().hex[:12]
            s = dict(id=sid, name=(str(name).strip() or f'스케줄 {len(self.data["schedules"])+1}')[:120], folders=folders, files=files, output=str(out), options=copy.deepcopy(options or {}), mode=mode, custom_merge=custom_merge is True, at=due, auto_start=auto_start is True, settle_seconds=settle, enabled=True, requested=False, observed={}, groups=[], last_scan=0, message='저장됨 · 병합은 후보별 승인 필요', created=self.clock())
            self.engine.remember_output(out)
            self.data['schedules'].append(s)
            self.save()
            return copy.deepcopy(s)

    def action(self, action, sid=None, **data):
        if action == "pause":
            if data.get("paused") is True:self.pause_requested.set()
            else:self.pause_requested.clear()
        with self.lock:
            if action == 'pause':
                self.data['paused'] = data.get('paused') is True
            else:
                s = self.find(sid)
                if action == 'run': s['requested'] = True; s['enabled'] = True
                elif action == 'toggle': s['enabled'] = data.get('enabled') is True
                elif action == 'remove':
                    if self.active == sid: raise ValueError('스케줄 준비 중입니다. 완료 후 제거하세요.')
                    self.data['schedules'].remove(s)
                elif action == 'approve':
                    g = next(g for g in s['groups'] if g['id'] == data.get('group'))
                    if g['status'] != 'review': raise ValueError('검토 대기 후보만 승인할 수 있습니다.')
                    paths = data.get('paths', [])
                    if not paths or len(paths) != len(set(paths)) or not set(paths).issubset({r['path'] for r in g['files']}): raise ValueError('후보 내 파일을 중복 없이 선택하세요.')
                    merge = data.get('merge') is True
                    if merge and (len(paths) < 2 or data.get('approved') is not True): raise ValueError('2개 이상 선택하고 병합 순서를 승인하세요.')
                    chosen = {p: i for i, p in enumerate(paths)}
                    rest = [r for r in g['files'] if r['path'] not in chosen]
                    if rest:
                        s['groups'].append(dict(id=uuid.uuid4().hex[:12], label=g['label']+' · 남은 파일', files=rest, status='review'))
                    g.update(files=sorted([r for r in g['files'] if r['path'] in chosen], key=lambda r: chosen[r['path']]), merge=merge, normalize=data.get('normalize') is True, status='approved')
                else: raise ValueError('알 수 없는 스케줄 작업')
            self.save()
            return {'ok': True}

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
                dirs[:] = sorted(d for d in dirs if not excluded((Path(base)/d).resolve()))
                for name in files:
                    p = (Path(base)/name).resolve()
                    if p.suffix.lower() in EXTENSIONS and not excluded(p): found.add(str(p))
        for name in s['files']:
            p = Path(name).resolve(strict=True)
            if not excluded(p): found.add(str(p))
        def natural(p):return [int(x) if x.isdigit() else x.casefold() for x in re.split(r"(\d+)",p)]
        return sorted(found,key=natural)

    def plan(self, s):
        now = self.clock()
        old = s['observed']; observed = {}; fresh = []
        claimed = {key(r) for g in s['groups'] for r in g['files']}
        # Already queued across all schedules, including removed jobs, are never silently repeated.
        claimed.update(self.data['ledger'])
        for path in self.paths(s):
            try: row = identity(path)
            except OSError: continue
            k = key(row)
            previous = old.get(path)
            since = previous['since'] if previous and previous['fingerprint'] == row else now
            observed[path] = {'fingerprint': row, 'since': since}
            if k in claimed: continue
            if s['mode'] == 'watch' and (now-since < s['settle_seconds'] or now-row['mtime_ns']/1e9 < s['settle_seconds']): continue
            fresh.append(row)
        s['observed'] = observed
        buckets = {}
        for row in fresh:
            date = date_of(row['path'])
            bucket = ('custom', '사용자가 지정한 순서') if s.get('custom_merge') else (str(Path(row['path']).parent), date or row['path'])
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
            g = dict(id=uuid.uuid4().hex[:12], label=date if s.get('custom_merge') or date_of(rows[0]['path']) else '날짜 없음 · '+Path(rows[0]['path']).name, files=rows, status='review' if review else 'approved', merge=False, normalize=False)
            s['groups'].append(g)
        s.update(last_scan=now, requested=False, message=f'후보 {len(fresh)}개 확인 · 같은 날짜 병합은 검토/승인 필요')
        if s['mode'] == 'once': s['scanned_once'] = True
        self.save()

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
                batches = [rows] if g.get('merge') else [[r] for r in rows]
                for i, batch in enumerate(batches):
                    # Partial successful batches remain durable if a later file fails.
                    if any(key(r) in self.data['ledger'] for r in batch): continue
                    origin = {'schedule_id': s['id'], 'schedule_name': s['name'], 'group_id': g['id'], 'files': batch}
                    j = engine.enqueue(paths=[r['path'] for r in batch], output=s['output'], approved=g.get('merge') is True, normalize=g.get('normalize') is True, name_index=i+1, schedule_origin=origin, **s['options'])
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
                                try: ids.extend(self.enqueue_group(s, g))
                                except Exception as e: g.update(status='failed', error=str(e)); self.save()
                        # Resume only never-started scheduled jobs. User-interrupted jobs require manual resume.
                        if s['auto_start'] and not self.pause_requested.is_set() and not self.stop.is_set():
                            ids = [j['id'] for j in self.engine.jobs if j.get('schedule_origin', {}).get('schedule_id') == s['id'] and j['status'] == 'pending']
                            if ids: self.engine.start(job_ids=ids); break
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
