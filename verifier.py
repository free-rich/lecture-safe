"""Independent, read-only media rechecks. Never opens the encoder queue for writing."""
import argparse, hashlib, json, os, secrets, threading, time, urllib.request
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from engine import Engine, Stopped, atomic_json, fingerprint

class Verifier:
    def __init__(self, root, main_url, token, ffmpeg=None, ffprobe=None):
        self.root=Path(root); self.root.mkdir(parents=True,exist_ok=True)
        self.engine=Engine(self.root/'worker',ffmpeg,ffprobe)
        self.main_url=main_url.rstrip('/'); self.token=token; self.lock=threading.RLock()
        self.db=self.root/'checks.json'
        self.checks=json.loads(self.db.read_text(encoding='utf-8')) if self.db.exists() else {}
        for c in self.checks.values():
            if c['status'] in ('pending','running'): c['status']='interrupted'
        self.thread=None; self.save()
    def save(self): atomic_json(self.db,self.checks)
    def jobs(self):
        req=urllib.request.Request(self.main_url+'/state',headers={'X-Token':self.token})
        with urllib.request.urlopen(req,timeout=10) as r: return json.load(r)['jobs']
    def enqueue(self,jid=None,all_done=False):
        # Keep the main-queue snapshot and insertion together across a reset.
        with self.lock:return self._enqueue(jid,all_done)
    def _enqueue(self,jid=None,all_done=False):
        jobs=[j for j in self.jobs() if j['status']=='done' and (all_done or j['id']==jid)]
        if not jobs: raise ValueError('검증 완료된 결과 작업을 찾을 수 없습니다.')
        with self.lock:
            count=0
            for j in jobs:
                prev=self.checks.get(j['id'],{})
                if prev.get('status') in ('pending','running'): continue
                self.checks[j['id']]={'id':j['id'],'output':j['output'],'job':j,'status':'pending','previous_sha256':prev.get('sha256'),'queued_at':time.time()};count+=1
            self.save()
            if not self.thread or not self.thread.is_alive():
                self.engine.stop.clear(); self.thread=threading.Thread(target=self.work,daemon=True);self.thread.start()
            return {'queued':count}
    def check(self,c):
        j=c['job']; path=Path(j['output']); before=fingerprint(path)
        if j.get('result_bytes') is not None and before['size']!=j['result_bytes']: raise ValueError('변환 완료 당시와 파일 크기가 다릅니다.')
        log=self.root/(j['id']+'-recheck.log'); self.engine.progress={'id':j['id'],'percent':0}
        self.engine.validate(j,path,log)
        sha=hashlib.sha256()
        with path.open('rb') as f:
            while True:
                if self.engine.stop.is_set(): raise Stopped('재검사 중지')
                block=f.read(4*1024**2)
                if not block: break
                sha.update(block)
        digest=sha.hexdigest()
        if before!=fingerprint(path): raise ValueError('검사 중 결과 파일이 변경되었습니다.')
        if c.get('previous_sha256') and digest!=c['previous_sha256']: raise ValueError('이전 재검사와 SHA-256이 다릅니다.')
        return {'sha256':digest,'verified':'duration+streams+full_decode+sha256','log':str(log),'bytes':before['size']}
    def work(self):
        while True:
            with self.lock:
                if self.engine.stop.is_set(): break
                c=next((c for c in self.checks.values() if c['status']=='pending'),None)
                if c is None: self.thread=None;return
                c.update(status='running',started_at=time.time());self.save()
            try:
                result=self.check(c)
                with self.lock: c.update(result,status='passed',finished_at=time.time())
            except Exception as e:
                with self.lock: c.update(status='interrupted' if self.engine.stop.is_set() else 'failed',error=str(e),finished_at=time.time())
            finally:
                with self.lock: self.save()
        with self.lock:
            for c in self.checks.values():
                if c['status']=='pending':c['status']='interrupted'
            self.save();self.thread=None
    def snapshot(self):
        with self.lock:
            return {'checks':[{k:v for k,v in c.items() if k!='job'} for c in self.checks.values()], 'running':bool(self.thread and self.thread.is_alive()),'progress':dict(self.engine.progress)}

def serve_verifier(verifier,port,watch_main=False):
    origin=verifier.main_url
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*a):pass
        def authorized(self):return self.headers.get('Host')==f'127.0.0.1:{port}' and self.headers.get('X-Token')==verifier.token and self.headers.get('Origin',origin)==origin
        def send(self,data,status=200):
            payload=json.dumps(data,ensure_ascii=False).encode();self.send_response(status)
            self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(payload)));self.send_header('Cache-Control','no-store')
            if self.headers.get('Origin')==origin:self.send_header('Access-Control-Allow-Origin',origin)
            self.end_headers();self.wfile.write(payload)
        def do_OPTIONS(self):
            if self.headers.get('Origin')!=origin:return self.send({},403)
            self.send_response(204);self.send_header('Access-Control-Allow-Origin',origin);self.send_header('Access-Control-Allow-Headers','X-Token, Content-Type');self.send_header('Access-Control-Allow-Methods','GET, POST, OPTIONS');self.end_headers()
        def do_GET(self):
            if not self.authorized():return self.send({},403)
            if self.path!='/state':return self.send({},404)
            self.send(verifier.snapshot())
        def do_POST(self):
            if not self.authorized():return self.send({},403)
            try:
                n=int(self.headers.get('Content-Length','0'))
                if not 0<n<10000:raise ValueError('요청 크기 오류')
                d=json.loads(self.rfile.read(n))
                if self.path=='/start':return self.send(verifier.enqueue(d.get('id'),d.get('all_done') is True))
                if self.path=='/stop':verifier.engine.halt();return self.send({'ok':True})
                self.send({},404)
            except Exception as e:self.send({'error':str(e)},400)
    import errno
    for attempt in range(30):
        try:
            server=ThreadingHTTPServer(('127.0.0.1',port),Handler);break
        except OSError as e:
            if e.errno!=errno.EADDRINUSE or attempt==29:raise
            time.sleep(.5)
    if watch_main:
        def monitor():
            failures=0
            while True:
                time.sleep(2)
                try:verifier.jobs();failures=0
                except Exception:
                    failures+=1
                    if failures>=3:
                        verifier.engine.halt();server.shutdown();return
        threading.Thread(target=monitor,daemon=True).start()
    try:server.serve_forever(.2)
    finally:verifier.engine.halt();server.server_close()

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--state',required=True);p.add_argument('--main-url',required=True);p.add_argument('--port',type=int,required=True);p.add_argument('--ffmpeg');p.add_argument('--ffprobe');a=p.parse_args()
    from app import instance_guard
    guard=instance_guard(a.state)
    v=Verifier(a.state,a.main_url,os.environ['LECTURE_SAFE_SESSION_TOKEN'],a.ffmpeg,a.ffprobe)
    try:serve_verifier(v,a.port,watch_main=True)
    except KeyboardInterrupt:pass
