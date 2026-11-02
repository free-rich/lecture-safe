"""Native desktop entry point. Frozen builds include Python, WebView bridge and FFmpeg."""
import argparse, json, os, sys, threading, tempfile
from pathlib import Path
from app import serve, instance_guard
from engine import Engine

def data_directory():
    if sys.platform=='darwin':return Path.home()/'Library'/'Application Support'/'Lecture Safe'
    return Path(os.environ.get('LOCALAPPDATA',str(Path.home()/'AppData'/'Local')))/'Lecture Safe'

def tool_path(name):
    suffix='.exe' if sys.platform=='win32' else ''
    bundled=Path(__file__).resolve().parent/'tools'/(name+suffix)
    if bundled.is_file():return str(bundled)
    import shutil
    found=os.environ.get(name.upper()) or shutil.which(name)
    if not found:raise RuntimeError('필수 도구가 없습니다: '+name)
    return found

class CloseController:
    """Never wait for a dialog, disk or backend from the native closing callback."""
    def __init__(self, active, confirm, cleanup, destroy, notice=lambda:None, error=lambda e:None):
        self.active,self.confirm,self.cleanup,self.destroy,self.notice,self.error=active,confirm,cleanup,destroy,notice,error
        self.lock=threading.Lock();self.pending=False;self.approved=False;self.worker=None

    def request(self):
        with self.lock:
            if self.approved:return True
            if self.pending:return False
            self.pending=True
            self.worker=threading.Thread(target=self._close,daemon=True,name='desktop-close')
            self.worker.start()
        return False

    def _close(self):
        try:
            if self.active() and not self.confirm():return
            self.notice()
            self.cleanup()
            with self.lock:self.approved=True
            self.destroy()
        except Exception as exc:
            with self.lock:self.approved=False
            self.error(exc)
        finally:
            with self.lock:self.pending=False

class DesktopAPI:
    def __init__(self):self.window=None
    def choose_folder(self):
        import webview
        result=self.window.create_file_dialog(webview.FileDialog.FOLDER)
        return str(result[0]) if result else None

    def choose_files(self):
        import webview
        result=self.window.create_file_dialog(webview.FileDialog.OPEN,allow_multiple=True,file_types=("영상 (*.mkv;*.mp4;*.mov;*.webm;*.flv;*.ts;*.m4v)",))
        return list(result) if result else []

def main():
    # Qt includes its browser engine. Do not load Windows CLR / Python.Runtime.dll.
    if sys.platform=='win32':
        os.environ['QT_API']='pyside6'
        import ctypes
        app_mutex=ctypes.windll.kernel32.CreateMutexW(None,False,'Local\\LectureSafeDesktop')
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('io.lecturesafe.desktop')
    import webview
    p=argparse.ArgumentParser();p.add_argument('--state');p.add_argument('--background',action='store_true');p.add_argument('--smoke-test',action='store_true');p.add_argument('--gui-smoke-test',action='store_true');a=p.parse_args()
    state=Path(a.state) if a.state else data_directory()
    try:guard=instance_guard(state)
    except (OSError,BlockingIOError):
        if a.smoke_test or a.gui_smoke_test:raise
        import urllib.request,webbrowser
        connection=json.loads((state/'connection.json').read_text(encoding='utf-8'))
        # Verify the local instance is alive before opening its session.
        with urllib.request.urlopen(connection['url'],timeout=3) as response:
            if response.status!=200:raise RuntimeError('실행 중인 앱에 연결할 수 없습니다.')
        # The app is already running in its own window. Opening its session address in the default
        # browser would put a second control surface on the same queue, so a repeated launch only
        # confirms that the running instance answers and ends. LECTURE_SAFE_OPEN_BROWSER=1 restores it.
        if os.environ.get('LECTURE_SAFE_OPEN_BROWSER')=='1':webbrowser.open(connection['url'])
        return
    ff,fp=tool_path('ffmpeg'),tool_path('ffprobe')
    engine=Engine(state,ff,fp)
    ready=threading.Event();context={}
    def started(url,server,verifier):context.update(url=url,server=server,verifier=verifier);ready.set()
    def backend():
        try:serve(engine,browser=False,ready=started)
        except Exception as e:context['error']=str(e);ready.set()
    thread=threading.Thread(target=backend,daemon=True);thread.start()
    if not ready.wait(30) or 'error' in context:raise RuntimeError(context.get('error','시작 시간이 초과됐습니다.'))
    if a.smoke_test:
        import urllib.request
        from urllib.parse import urlparse,parse_qs
        parsed=urlparse(context['url']);token=parse_qs(parsed.query)['token'][0]
        request=urllib.request.Request(context['url'].split('/?')[0]+'/state',headers={'X-Token':token})
        with urllib.request.urlopen(request) as response:assert 'jobs' in json.load(response)
        info={'platform':sys.platform,'frozen':bool(getattr(sys,'frozen',False)),'ffmpeg':Path(ff).name,'ffprobe':Path(fp).name,'encoders':engine.capabilities(),'server_ok':True}
        (state/'smoke-test.json').write_text(json.dumps(info,indent=2));context['server'].shutdown();thread.join(20);return
    if a.background:
        try:
            while thread.is_alive():thread.join(1)
        except KeyboardInterrupt:context['server'].shutdown();thread.join(20)
        return
    loaded=threading.Event()
    api=DesktopAPI()
    webview.settings['ALLOW_DOWNLOADS']=True
    window=webview.create_window('Lecture Safe',context['url'],js_api=api,width=1180,height=880,min_size=(850,600),text_select=True,background_color='#101723')
    api.window=window
    window.events.loaded+=loaded.set
    def has_active_work():
        active=bool(engine.worker and engine.worker.is_alive()) or any(c.get('status')=='checking' for c in list(engine.tail_checks.values()))
        v=context.get('verifier');active=active or bool(v and v.thread and v.thread.is_alive())
        if not active:
            try:active=bool(json.loads((state/'schedules.json').read_text(encoding='utf-8'))['schedules'])
            except (OSError,ValueError,KeyError):pass
        return active
    def cleanup():
        context['server'].shutdown()
        # Wait outside the UI thread so FFmpeg stop and queue persistence can finish.
        thread.join()
    def confirm_close():
        if a.gui_smoke_test:
            # Closing callback has returned; the native UI must still service JS.
            context['close_ui_responsive']=window.evaluate_js('document.title.length>0') is True
            if not context['close_ui_responsive']:raise RuntimeError('UI blocked during close confirmation')
            return True
        return window.create_confirmation_dialog('진행 중인 작업','앱을 닫으면 변환/재검사와 폴더 감시·예약이 중단됩니다. 다음 실행에서 다시 확인합니다. 종료할까요?')
    def close_error(error):
        (state/'shutdown-error.txt').write_text(str(error),encoding='utf-8')
        try:window.set_title('Lecture Safe — 종료 실패 · 다시 시도하세요 (shutdown-error.txt 확인)')
        except Exception:pass
    closer=CloseController(lambda:True if a.gui_smoke_test else has_active_work(),confirm_close,cleanup,window.destroy,
        lambda:window.set_title('Lecture Safe — 작업 정리 후 종료 중…'),close_error)
    window.events.closing+=closer.request
    def gui_check():
        try:
            import time
            if not loaded.wait(45):raise RuntimeError('GUI page did not load')
            deadline=time.monotonic()+15
            while True:
                info=window.evaluate_js("({title:document.title,encoder:document.getElementById('encoder').value,bridge:!!(window.pywebview&&window.pywebview.api&&window.pywebview.api.choose_folder),dashboard:typeof enqueue==='function',smartCompression:!!(document.getElementById('compressionStrategy')?.value==='smart'&&document.getElementById('smartQuality')?.value==='text'),folderPicker:!!(typeof chooseLocalFolder==='function'&&typeof chooseLocalFiles==='function'&&document.getElementById('localPicker')&&Array.from(document.querySelectorAll('.desktopOnly')).every(e=>!e.hidden)),automationGroups:!!(document.getElementById('automationPanel')&&typeof automationSaveGroup==='function'&&document.getElementById('saveRunSchedule')),scheduling:!!(document.getElementById('schedulePanel')&&document.getElementById('saveSchedule')&&window.pywebview?.api?.choose_files),editControls:!!(document.getElementById('cutPanel')&&document.getElementById('hardwareInfo')&&document.getElementById('nameTemplate')&&document.getElementById('proresProfile')&&document.getElementById('preset')&&document.getElementById('tailBatchStart')),timingControls:!!(document.getElementById('prequeueEstimate')&&document.getElementById('timingSummary')),nvidiaButton:!!document.getElementById('checkNvidia'),nvencOption:!!document.querySelector('option[value=hevc_nvenc]')})")
                if info and info.get('bridge') and info.get('dashboard') and info.get('scheduling') and info.get('automationGroups') and info.get('folderPicker') and info.get('smartCompression') and info.get('editControls') and info.get('timingControls') and info.get('nvidiaButton') and info.get('nvencOption') and (sys.platform!='win32' or info.get('encoder')=='libx265'):break
                if time.monotonic()>deadline:raise RuntimeError('GUI bridge/dashboard did not initialize: '+repr(info))
                time.sleep(.25)
            # Exercise the template buttons in the packaged renderer without touching a queue.
            info['name_input_buttons']=window.evaluate_js("""(()=>{const input=document.getElementById('nameTemplate'),saved=input.value;try{input.value='강의';input.setSelectionRange(0,2);document.querySelectorAll('#nameInsertions button')[3].click();if(input.value!=='(강의)')return false;resetNameTemplate();insertNamePart('{n}');return input.value==='{name}{n}'}finally{input.value=saved;requestNames()}})()""")
            if not info['name_input_buttons']:raise RuntimeError('Name template insertion buttons failed')
            info['catalog_controls']=window.evaluate_js("!!(document.getElementById('excludeCompleted')&&document.getElementById('removeCatalog')&&typeof removeCatalogSelection==='function')")
            if not info['catalog_controls']:raise RuntimeError('Catalog controls missing')
            info['maintenance_controls']=window.evaluate_js("!!(document.getElementById('clearCompleted')&&document.getElementById('freshStart'))")
            if not info['maintenance_controls']:raise RuntimeError('History controls missing')
            info['continuous_queue_controls']=window.evaluate_js("!!(document.getElementById('queueAutomatic')&&document.getElementById('queueParallel')&&typeof stopQueueJob==='function'&&typeof resumeQueueJob==='function')")
            if not info['continuous_queue_controls']:raise RuntimeError('Queue controls missing')
            info['schedule_feedback_controls']=window.evaluate_js("(()=>{automationPlan();return !!document.getElementById('applyGroup')&&!!document.getElementById('newScheduleWork')&&typeof automationStartNewWork==='function'&&document.getElementById('schedulePlan').textContent.includes('아직 저장/실행하지 않았습니다')})()")
            if not info['schedule_feedback_controls']:raise RuntimeError('Schedule feedback controls missing')
            if sys.platform=='win32' and 'clr' in sys.modules:raise RuntimeError('Unexpected CLR dependency')
            info.update(platform=sys.platform,frozen=bool(getattr(sys,'frozen',False)),renderer='qt' if sys.platform=='win32' else 'cocoa',clr_loaded='clr' in sys.modules)
            (state/'gui-smoke-test.json').write_text(json.dumps(info,indent=2),encoding='utf-8')
        except Exception as error:context['gui_error']=error
        finally:closer.request()
    icon=Path(__file__).resolve().parent/'assets'/'lecture-safe.png'
    try:
        webview.start(func=gui_check if a.gui_smoke_test else None,gui='qt' if sys.platform=='win32' else None,private_mode=True,icon=str(icon))
        if 'gui_error' in context:raise context['gui_error']
        if a.gui_smoke_test:
            info=json.loads((state/'gui-smoke-test.json').read_text(encoding='utf-8'))
            info['close_ui_responsive']=context.get('close_ui_responsive',False)
            info['backend_stopped_on_close']=not thread.is_alive()
            (state/'gui-smoke-test.json').write_text(json.dumps(info,indent=2),encoding='utf-8')
            if not all(info[k] for k in ('close_ui_responsive','backend_stopped_on_close')):raise RuntimeError('Graceful close failed')
    finally:context['server'].shutdown();thread.join(20)

if __name__=='__main__':
    try:main()
    except Exception as e:
        import traceback
        target=Path(tempfile.gettempdir())/'lecture-safe-startup-error.txt'
        target.write_text(traceback.format_exc(),encoding='utf-8')
        if sys.stderr:print(str(e),file=sys.stderr)
        if '--smoke-test' in sys.argv or '--gui-smoke-test' in sys.argv: sys.exit(1)
        try:
            import tkinter.messagebox
            tkinter.messagebox.showerror('Lecture Safe',str(e)+'\n로그: '+str(target))
        except Exception:pass
        sys.exit(1)
