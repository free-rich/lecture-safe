"""Per-computer progress file on a shared folder, plus a merged read-only view for a live dashboard.

Each computer writes ``<dir>/<device>.json`` every few seconds. Any instance can read all of
them. Nothing here touches media or the queue; it only reads Engine.snapshot().
"""
import json
import os
import re
import socket
import threading
import time
from pathlib import Path

STALE_SECONDS = 90
DEVICE = re.compile(r'[A-Za-z0-9가-힣_-]{1,24}')
ACTIVE = ('encoding', 'validating')
OPEN = ('pending', 'interrupted') + ACTIVE


def build_status(snapshot, device, now=None, previous=None):
    """Pure: turn an Engine snapshot into the compact status document."""
    now = now or time.time()
    jobs = snapshot.get('jobs', [])
    live = snapshot.get('active_progress', {})
    total = done = 0.0
    counts = {}
    folders = {}
    rows = []
    for job in jobs:
        status = 'paused' if job.get('user_paused') and job['status'] in ('pending', 'interrupted') else job['status']
        counts[status] = counts.get(status, 0) + 1
        if job['status'] in ('cancelled', 'superseded'):
            continue
        seconds = float(job.get('duration') or 0)
        percent = 100.0 if job['status'] == 'done' else float(live.get(job['id'], {}).get('percent', 0) or 0)
        total += seconds
        done += seconds * percent / 100
        out = str(job.get('output') or '').replace('\\', '/')
        folder = out.rsplit('/', 1)[0].rsplit('/', 1)[-1] if '/' in out else '(미지정)'
        item = folders.setdefault(folder, dict(folder=folder, jobs=0, done_jobs=0, seconds=0.0, done_seconds=0.0))
        item['jobs'] += 1; item['done_jobs'] += job['status'] == 'done'
        item['seconds'] += seconds; item['done_seconds'] += seconds * percent / 100
        if job['status'] in ACTIVE:
            sources = job.get('sources') or [{}]
            rows.append(dict(id=job['id'], name=Path(str(sources[0].get('path', ''))).name + (f' 외 {len(sources) - 1}개' if len(sources) > 1 else ''),
                             status=job['status'], percent=round(percent, 1), speed=live.get(job['id'], {}).get('speed', ''),
                             hours=round(seconds / 3600, 2)))
    control = snapshot.get('queue_control', {})
    rate = None
    if previous and previous.get('t') and not control.get('hold') and not previous.get('hold') and now > previous['t']:
        delta = (done - previous['done']) / (now - previous['t'])
        if delta >= 0:
            rate = delta if previous.get('rate') is None else previous['rate'] * .8 + delta * .2
    elif previous:
        rate = previous.get('rate')
    remaining = max(0.0, total - done)
    # A rate near zero (idle gap between jobs) or a rounding remainder must not become an absurd ETA.
    if remaining < 1:
        eta = 0
    elif rate and rate > 1e-3:
        eta = min(round(remaining / rate), 30 * 86400)
    else:
        eta = None
    doc = dict(device=device, host=socket.gethostname(), updated=now, platform=snapshot.get('platform'),
               hold=dict(on=bool(control.get('hold')), mode=control.get('hold_mode'), reason=control.get('hold_reason'), frozen=bool(control.get('frozen'))),
               totals=dict(jobs=sum(counts.values()), counts=counts, hours_total=round(total / 3600, 2), hours_done=round(done / 3600, 2),
                           percent=round(done / total * 100, 1) if total else 0.0, eta_seconds=eta, speed_x=round(rate, 2) if rate else None),
               active=rows, folders=sorted(({**f, 'hours': round(f['seconds'] / 3600, 2), 'percent': round(f['done_seconds'] / f['seconds'] * 100, 1) if f['seconds'] else 0.0}
                                            for f in folders.values()), key=lambda f: f['folder'])[:400])
    for f in doc['folders']:
        f.pop('seconds'); f.pop('done_seconds')
    state = dict(t=now, done=done, rate=rate, hold=bool(control.get('hold')))
    return doc, state


def read_all(directory, now=None):
    now = now or time.time()
    result = []
    try:
        names = sorted(n for n in os.listdir(directory) if n.endswith('.json'))
    except OSError:
        # Some SMB mounts fail to list a folder yet open files by name; try the usual device files.
        names = ['Mac.json', 'PC.json']
    for path in (Path(directory) / n for n in names):
        try:
            doc = json.loads(path.read_text(encoding='utf-8'))
            if not isinstance(doc, dict) or 'device' not in doc:
                continue
        except (OSError, ValueError):
            continue
        doc['stale'] = now - float(doc.get('updated', 0)) > STALE_SECONDS
        result.append(doc)
    return result


class Exporter:
    def __init__(self, engine, scheduler=None, interval=5):
        self.engine, self.interval = engine, interval
        self.config_path = Path(engine.root) / 'progress-export.json'
        self.device = ''; self.directory = ''; self.state = None; self.thread = None; self._write_lock = threading.Lock()
        try:
            data = json.loads(self.config_path.read_text(encoding='utf-8'))
            self.device, self.directory = data.get('device', ''), data.get('dir', '')
        except (OSError, ValueError):
            pass

    def configure(self, device, directory):
        if not DEVICE.fullmatch(str(device)):
            raise ValueError('장비 이름은 24자 이하의 글자·숫자·_-만 쓰세요. 예: PC, Mac')
        folder = Path(str(directory)).expanduser()
        if not folder.is_dir():
            raise ValueError('진행률을 저장할 공유 폴더가 없습니다.')
        probe = folder / f'.write-test-{os.getpid()}'
        try:
            probe.write_text('x'); probe.unlink()
        except OSError:
            raise ValueError('그 폴더에 쓸 수 없습니다.')
        self.device, self.directory = str(device), str(folder.resolve())
        tmp = self.config_path.with_suffix('.tmp')
        tmp.write_text(json.dumps(dict(device=self.device, dir=self.directory), ensure_ascii=False), encoding='utf-8'); os.replace(tmp, self.config_path)
        self.start()
        return self.status()

    def status(self):
        return dict(device=self.device, dir=self.directory, running=bool(self.thread and self.thread.is_alive()))

    def write_once(self, now=None):
        if not (self.device and self.directory):
            return None
        with self._write_lock:  # the loop thread and a manual call must not share the temp file
            doc, self.state = build_status(self.engine.snapshot(), self.device, now, self.state)
            target = Path(self.directory) / f'{self.device}.json'
            tmp = target.with_suffix('.tmp')
            tmp.write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8'); os.replace(tmp, target)
        return doc

    def start(self):
        if self.thread and self.thread.is_alive():
            return
        def loop():
            while self.device and self.directory:
                try:
                    self.write_once()
                except Exception:
                    pass  # a missing network share must never disturb conversion
                time.sleep(self.interval)
        self.thread = threading.Thread(target=loop, daemon=True, name='progress-export'); self.thread.start()

    def views(self):
        return read_all(self.directory) if self.directory and Path(self.directory).is_dir() else []
