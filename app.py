#!/usr/bin/env python3
"""Loopback-only dashboard; no external dependencies, no cloud or uploads."""
import argparse, json, secrets, signal, threading, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs
from engine import Engine


def serve(engine, host='127.0.0.1', port=0, browser=True, ready=None):
    token = __import__('os').environ.get('LECTURE_SAFE_SESSION_TOKEN') or secrets.token_urlsafe(32)
    busy = threading.Lock()
    from scheduling import Scheduler
    scheduler = Scheduler(engine, busy)
    from progress_export import Exporter
    exporter = Exporter(engine); exporter.start()
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def send(self,data,status=200,mime='application/json'):
            if not isinstance(data,bytes): data=json.dumps(data,ensure_ascii=False).encode()
            self.send_response(status); self.send_header('Content-Type',mime); self.send_header('Content-Length',str(len(data)))
            self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff'); self.send_header('X-Frame-Options','DENY')
            self.end_headers(); self.wfile.write(data)
        def authorized(self):
            return self.headers.get('Host')==f'{host}:{self.server.server_port}' and (self.headers.get('X-Token')==token or parse_qs(urlparse(self.path).query).get('token')==[token])
        def do_GET(self):
            if not self.authorized(): return self.send({'error':'접근 거부'},403)
            path=urlparse(self.path).path
            if path=='/': return self.send(Path(__file__).with_name('dashboard.html').read_bytes().replace(b'__TOKEN__',token.encode()),mime='text/html; charset=utf-8')
            if path=='/manual':
                import re
                document=Path(__file__).with_name('manual.html').read_text(encoding='utf-8')
                document=re.sub(r'(src|href)="manual-images/([^"]+)"',lambda m:m[1]+'="/manual-images/'+m[2]+'?token='+token+'"',document)
                return self.send(document.encode(),mime='text/html; charset=utf-8')
            if path.startswith('/manual-images/'):
                import re
                name=path.rsplit('/',1)[-1]
                if not re.fullmatch(r'[0-9a-z-]+\.png',name):return self.send({},404)
                p=Path(__file__).with_name('manual-images')/name
                if p.is_file():return self.send(p.read_bytes(),mime='image/png')
                return self.send({},404)
            if path=='/file-picker.js':return self.send(Path(__file__).with_name('file-picker.js').read_bytes(),mime='application/javascript; charset=utf-8')
            if path=='/automation-ui.js':return self.send(Path(__file__).with_name('automation-ui.js').read_bytes(),mime='application/javascript; charset=utf-8')
            if path=='/queue-control-ui.js':return self.send(Path(__file__).with_name('queue-control-ui.js').read_bytes(),mime='application/javascript; charset=utf-8')
            if path=='/maintenance-ui.js':return self.send(Path(__file__).with_name('maintenance-ui.js').read_bytes(),mime='application/javascript; charset=utf-8')
            if path=='/state':
                snapshot=engine.snapshot();snapshot['scheduling']=scheduler.snapshot();return self.send(snapshot)
            if path=='/live':return self.send(Path(__file__).with_name('progress_live.html').read_bytes().replace(b'__TOKEN__',token.encode()),mime='text/html; charset=utf-8')
            if path=='/live/status':return self.send({'devices':exporter.views(),'export':exporter.status()})
            if path=='/schedules': return self.send(scheduler.snapshot())
            if path=='/report': return self.send(engine.report().read_bytes(),mime='text/csv; charset=utf-8')
            if path.startswith('/frame/'):
                name=path.removeprefix('/frame/')
                if not __import__('re').fullmatch(r'[a-f0-9]{12}-(source|result)\.png',name): return self.send({},404)
                p=engine.root/name
                if p.exists(): return self.send(p.read_bytes(),mime='image/png')
            return self.send({},404)
        def do_POST(self):
            if not self.authorized(): return self.send({'error':'접근 거부'},403)
            origin=self.headers.get('Origin')
            if origin and origin!=f'http://{host}:{self.server.server_port}': return self.send({},403)
            try:
                length=int(self.headers.get('Content-Length','0'))
                if not 0<length<5000000: raise ValueError('요청 크기 초과')
                data=json.loads(self.rfile.read(length))
                if not isinstance(data,dict):raise ValueError('요청은 JSON 객체여야 합니다.')
                path=urlparse(self.path).path
                if path=='/browse':
                    from local_picker import browse
                    return self.send(browse(**data))
                if path=='/create-folder':
                    from local_picker import create_folder
                    return self.send(create_folder(**data))
                if path=='/browser':webbrowser.open(url);return self.send({'ok':True})
                if path in ('/plan/preview','/plan/import'):
                    import plan_import
                    plan=plan_import.build(plan_import.load_rows(data['csv']),batches=data.get('batches'),path_map=data.get('path_map'))
                    if path=='/plan/preview':return self.send(plan_import.public(plan))
                    plan=plan_import.decide(plan,data.get('decisions'))
                    return self.send(plan_import.apply(scheduler,plan,device=data.get('device','pc'),audio_mode=data.get('audio_mode','mono'),run_now=data.get('run_now') is True,tail_policy=data.get('tail_policy','auto')))
                if path=='/schedules/save':
                    data['options']=dict(data.get('options') or {});data['options'].setdefault('strategy','smart');data['options'].setdefault('smart_quality','text')
                    return self.send(scheduler.create(**data))
                if path.startswith('/schedules/'):
                    return self.send(scheduler.action(path.rsplit('/',1)[-1], **data))
                if path=='/output-names':return self.send(engine.output_names(**data))
                if path=='/estimate':return self.send(engine.estimate_selection(**data))
                if path=='/stop-tail':engine.stop_tail();return self.send({'ok':True})
                if path=='/stop':
                    scheduler.action('pause',paused=True);engine.halt();return self.send({'ok':True})
                if path=='/start':
                    if not busy.acquire(blocking=False): raise ValueError('분석/도구 확인 중입니다.')
                    try: engine.start(automatic=True)
                    finally: busy.release()
                    return self.send({'ok':True})
                if path=='/catalog-remove':return self.send(engine.remove_catalog(data.get('paths')))
                if path=='/clear-completed':return self.send(engine.clear_completed())
                if path=='/reset':
                    from maintenance import reset_application
                    return self.send(reset_application(engine,scheduler,verifier,busy,confirmed=data.get('confirmed')))
                if path=='/progress/config':return self.send(exporter.configure(data.get('device'),data.get('dir')))
                if path=='/queue/pause':return self.send(engine.pause_all(data.get('mode','suspend'),data.get('reason','사용자 일시정지')))
                if path=='/queue/resume':return self.send(engine.resume_all())
                if path=='/queue/watch':return self.send(engine.set_watch_apps(data.get('apps',[])))
                if path=='/queue-settings':return self.send(engine.configure_queue(**data))
                if path=='/stop-job':engine.halt_job(data['id']);return self.send({'ok':True})
                if path=='/resume-job':engine.resume_job(data['id']);return self.send({'ok':True})
                if path=='/remove': return self.send(engine.remove(jid=data.get('id'),pending_only=data.get('pending_only') is True))
                if path=='/retry': engine.retry(data['id']); return self.send({'ok':True})
                if path=='/enqueue':
                    if not busy.acquire(blocking=False): raise ValueError('분석 중입니다.')
                    data.setdefault('strategy','smart');data.setdefault('smart_quality','text')
                    try: result=engine.enqueue(**data)
                    finally: busy.release()
                    return self.send(result)
                if path in ('/scan','/capabilities','/check-nvidia','/check-encoder','/analyze-tail','/analyze-tails'):
                    if engine.snapshot()['running'] or not busy.acquire(blocking=False): raise ValueError('다른 작업이 진행 중입니다.')
                    def run():
                        try:
                            if path=='/scan': engine.scan(data['folder'],data.get('output'),exclude_completed=data.get('exclude_completed',False))
                            elif path=='/analyze-tails':engine.analyze_tails(**data)
                            elif path=='/analyze-tail':engine.analyze_tail(**data)
                            elif path=='/check-encoder':engine.check_encoder(**data)
                            elif path=='/check-nvidia': engine.check_nvidia(data.get('gpu_index'))
                            else: engine.message='빌드에 포함된 인코더 (장치 사용 가능 여부는 미리보기로 확인): '+', '.join(engine.capabilities())
                        except Exception as e: engine.message='실패: '+str(e)
                        finally: busy.release()
                    threading.Thread(target=run,daemon=True).start(); return self.send({'ok':True})
                if path=='/open':
                    import os, subprocess, sys
                    j=next(j for j in engine.jobs if j['id']==data['id'])
                    target=j['sources'][0]['path'] if data.get('source') else j['output']
                    if not data.get('source') and j['status']!='done': raise ValueError('검증 완료 후 열 수 있습니다.')
                    if sys.platform=='win32': os.startfile(target)
                    else: subprocess.Popen(['open' if sys.platform=='darwin' else 'xdg-open',target])
                    return self.send({'ok':True})
                raise ValueError('알 수 없는 작업')
            except Exception as e: self.send({'error':str(e)},400)
    server=ThreadingHTTPServer((host,port),Handler)
    from verifier import Verifier, serve_verifier
    verifier=None
    try:
        import urllib.request
        request=urllib.request.Request(f'http://{host}:{server.server_port+1}/state',headers={'X-Token':token})
        with urllib.request.urlopen(request,timeout=2) as response: json.load(response)
    except Exception:
        verifier=Verifier(engine.root/'rechecks',f'http://{host}:{server.server_port}',token,engine.ffmpeg,engine.ffprobe)
        threading.Thread(target=serve_verifier,args=(verifier,server.server_port+1),daemon=True).start()
    url=f'http://{host}:{server.server_port}/?token={token}'
    if not getattr(__import__('sys'),'frozen',False) and __import__('sys').stdout: print('Lecture Safe:',url,flush=True)
    connection=engine.root/'connection.json'
    connection.write_text(json.dumps({'url':url,'pid':__import__('os').getpid()}),encoding='utf-8')
    if __import__('os').name!='nt':connection.chmod(0o600)
    # Resume only pending jobs; interrupted/user-paused jobs require explicit user action.
    if engine.queue_automatic:engine.configure_queue(automatic=True)
    if engine.watch_apps:engine.set_watch_apps(engine.watch_apps)
    scheduler.start()
    if ready: ready(url,server,verifier)
    if browser: webbrowser.open(url)
    try: server.serve_forever(poll_interval=0.2)
    finally:
        scheduler.stop.set()
        if scheduler.thread:scheduler.thread.join(timeout=15)
        connection.unlink(missing_ok=True)
        engine.halt(disable_automatic=False);engine.stop_tail()
        if verifier: verifier.engine.halt()
        if engine.worker: engine.worker.join(timeout=15)
        server.server_close()

def instance_guard(state):
    Path(state).mkdir(parents=True,exist_ok=True)
    guard=(Path(state)/'app.lock').open('a+b')
    if __import__('os').name == 'nt':
        import msvcrt
        guard.seek(0); guard.write(b'0'); guard.flush(); guard.seek(0)
        msvcrt.locking(guard.fileno(),msvcrt.LK_NBLCK,1)
    else:
        import fcntl
        fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
    return guard

if __name__=='__main__':
    p=argparse.ArgumentParser(description='OBS Lecture Safe 로컬 대시보드')
    p.add_argument('--state',default=str(Path(__file__).parent/'state'))
    p.add_argument('--ffmpeg'); p.add_argument('--ffprobe'); p.add_argument('--port',type=int,default=0); p.add_argument('--no-browser',action='store_true')
    a=p.parse_args()
    try:
        guard=instance_guard(a.state)
        serve(Engine(a.state,a.ffmpeg,a.ffprobe),port=a.port,browser=not a.no_browser)
    except KeyboardInterrupt: pass
