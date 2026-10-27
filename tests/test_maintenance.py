import copy,json,os,tempfile,threading,time,unittest,urllib.request,urllib.error
from pathlib import Path
from unittest.mock import Mock,patch
from engine import Engine,atomic_json
from completed import stamp
from scheduling import Scheduler
from verifier import Verifier
from maintenance import reset_application


class Maintenance(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name).resolve();self.source=self.base/'original.mkv';self.output=self.base/'output.mkv'
        self.source.write_bytes(b'original');self.output.write_bytes(b'final result')
        self.e=Engine(self.base/'state');self.busy=threading.Lock();self.s=Scheduler(self.e,self.busy)
        self.v=Verifier(self.e.root/'rechecks','http://127.0.0.1:1','synthetic')
        self.job=dict(id='abcdef123456',status='done',output=str(self.output),sources=[dict(path=str(self.source),**stamp(self.source))],duration=3,sample=None,encoder='libx265',bitrate=2500,crf=23,preset='ultrafast',audio_mode='preserve',normalization=None,verified='duration+streams+full_decode',result_bytes=self.output.stat().st_size,finished_at=time.time(),elapsed_seconds=2)
        self.e.jobs=[copy.deepcopy(self.job)];self.e.save()
    def reset(self,**kw):return reset_application(self.e,self.s,self.v,self.busy,**kw)
    def test_clear_completed_during_other_encoding_keeps_everything_else(self):
        pending=dict(self.job,id='bbbbbbbbbbbb',status='pending');active=dict(self.job,id='cccccccccccc',status='encoding');failed=dict(self.job,id='dddddddddddd',status='failed')
        self.e.jobs += [pending,active,failed];self.e.worker=Mock();self.e.worker.is_alive.return_value=True
        self.e.time_history=[{'job_id':self.job['id'],'elapsed_seconds':2,'status':'done'}]
        self.s.data['ledger']={'claim':{'job_id':self.job['id']}}
        self.assertEqual(self.e.clear_completed(),{'removed':1})
        self.assertEqual(self.e.jobs,[pending,active,failed]);self.assertTrue(self.e.completed.matches(self.source))
        self.assertEqual(len(self.e.time_history),1);self.assertIn('claim',self.s.data['ledger'])
        self.assertEqual(self.source.read_bytes(),b'original');self.assertEqual(self.output.read_bytes(),b'final result')
    def test_clear_completed_empty_is_idempotent(self):
        self.assertEqual(self.e.clear_completed()['removed'],1);self.assertEqual(self.e.clear_completed()['removed'],0)
    def test_reset_requires_explicit_confirmation(self):
        for value in (False,None,'true',1):
            with self.assertRaises(ValueError):self.reset(confirmed=value)
        self.assertEqual(len(self.e.jobs),1)
    def test_reset_rejects_busy_analysis_without_changing_state(self):
        self.busy.acquire()
        try:
            with self.assertRaises(ValueError):self.reset(confirmed=True)
            self.assertEqual(self.e.jobs[0]['status'],'done')
        finally:self.busy.release()
    def test_reset_rejects_encoder_and_does_not_stop_it(self):
        self.e.worker=Mock();self.e.worker.is_alive.return_value=True
        with patch.object(self.e,'halt') as halt:
            with self.assertRaises(ValueError):self.reset(confirmed=True)
            halt.assert_not_called()
        self.assertEqual(len(self.e.jobs),1)
    def test_reset_rejects_verifier_and_does_not_stop_it(self):
        self.v.thread=Mock();self.v.thread.is_alive.return_value=True
        with patch.object(self.v.engine,'halt') as halt:
            with self.assertRaises(ValueError):self.reset(confirmed=True)
            halt.assert_not_called()
        self.assertEqual(len(self.e.jobs),1)
    def test_reset_rejects_tail_and_encoder_check(self):
        for attribute,value in [('tail_batch',{'status':'running'}),('encoder_checks',{'libx265':{'status':'checking'}})]:
            previous=getattr(self.e,attribute);setattr(self.e,attribute,value)
            with self.assertRaises(ValueError):self.reset(confirmed=True)
            setattr(self.e,attribute,previous)
    def test_reset_is_fresh_after_restart_and_never_deletes_media(self):
        self.s.data.update(library=[{'id':'old'}],schedules=[{'id':'old','observed':{}}],ledger={'old':{'job_id':'old'}})
        self.e.catalog=[self.job['sources'][0]];self.e.input_root=self.base
        self.e.time_history=[{'job_id':self.job['id'],'status':'done','elapsed_seconds':2}]
        self.e.tail_checks={'old':{}};self.e.smart_cache={'old':{}};self.e.output_folders={str(self.base)}
        self.v.checks={'old':{'status':'passed','job':self.job}};self.v.save()
        log=self.e.root/(self.job['id']+'.log');log.write_text('old personal paths')
        checklog=self.v.root/(self.job['id']+'-recheck.log');checklog.write_text('old recheck')
        unknown=self.e.root/'keep.txt';unknown.write_text('user file')
        nested=self.e.root/'keep-folder';nested.mkdir();(nested/'recording.mkv').write_bytes(b'nested media')
        connection=self.e.root/'connection.json';connection.write_text('live discovery');lock=self.e.root/'app.lock';lock.write_text('live lock')
        result=self.reset(confirmed=True);self.assertTrue(result['reset'])
        self.assertFalse(log.exists());self.assertFalse(checklog.exists());self.assertTrue(unknown.exists())
        self.assertEqual(connection.read_text(),'live discovery');self.assertEqual(lock.read_text(),'live lock')
        self.assertEqual(self.source.read_bytes(),b'original');self.assertEqual(self.output.read_bytes(),b'final result');self.assertEqual((nested/'recording.mkv').read_bytes(),b'nested media')
        reopened=Engine(self.e.root);s=Scheduler(reopened,threading.Lock());v=Verifier(self.v.root,'http://127.0.0.1:1','synthetic')
        self.assertEqual(reopened.jobs,[]);self.assertEqual(reopened.time_history,[]);self.assertEqual(reopened.tail_checks,{})
        self.assertEqual(reopened.smart_cache,{});self.assertEqual(reopened.output_folders,set());self.assertFalse(reopened.completed.matches(self.source))
        self.assertEqual(s.data['schedules'],[]);self.assertEqual(s.data['library'],[]);self.assertEqual(s.data['ledger'],{});self.assertEqual(v.checks,{})
        self.assertEqual(len(reopened.report().read_text(encoding='utf-8-sig').splitlines()),1)
    def test_reset_skips_app_shaped_media_and_symlinks(self):
        generated=self.e.root/'123456abcdef-source.png';generated.write_bytes(b'input image')
        self.e.catalog.append({'path':str(generated)})
        link=self.e.root/'123456abcdef.log'
        try:link.symlink_to(self.source)
        except OSError:link=None
        self.reset(confirmed=True)
        self.assertEqual(generated.read_bytes(),b'input image');self.assertEqual(self.source.read_bytes(),b'original')
        if link:self.assertTrue(link.is_symlink())
    def test_log_cleanup_failure_keeps_reset_success_and_reports_warning(self):
        log=self.e.root/(self.job['id']+'.log');log.write_text('locked log')
        original=Path.unlink
        def unlink(path,*args,**kwargs):
            if path==log:raise PermissionError('locked')
            return original(path,*args,**kwargs)
        with patch.object(Path,'unlink',unlink):result=self.reset(confirmed=True)
        self.assertTrue(result['reset']);self.assertEqual(len(result['cleanup_warnings']),1);self.assertEqual(self.e.jobs,[])


class MaintenanceHTTP(unittest.TestCase):
    def test_reset_auth_origin_confirmation_and_fresh_snapshot(self):
        from app import serve
        with tempfile.TemporaryDirectory() as tmp:
            e=Engine(Path(tmp)/'state');ready=threading.Event();context={}
            def started(url,server,verifier):context.update(url=url,server=server,verifier=verifier);ready.set()
            with patch.dict(os.environ,{'LECTURE_SAFE_SESSION_TOKEN':'synthetic-maintenance-test'}),patch('builtins.print'):
                thread=threading.Thread(target=serve,args=(e,),kwargs={'browser':False,'ready':started});thread.start();self.assertTrue(ready.wait(20))
            base=context['url'].split('/?')[0]
            def request(path,data,token='synthetic-maintenance-test',origin=None):
                headers={'X-Token':token,'Content-Type':'application/json'}
                if origin:headers['Origin']=origin
                req=urllib.request.Request(base+path,data=json.dumps(data).encode(),headers=headers)
                return urllib.request.urlopen(req,timeout=10)
            try:
                for path in ('/reset','/clear-completed','/schedules/new-work'):
                    for kwargs in ({'token':'wrong'},{'origin':'https://untrusted.example'}):
                        with self.assertRaises(urllib.error.HTTPError) as error:request(path,{'confirmed':True},**kwargs)
                        self.assertEqual(error.exception.code,403)
                        error.exception.close()
                for action in ('update','run','remove'):
                    with self.assertRaises(urllib.error.HTTPError) as error:
                        request('/schedules/'+action,{'sid':'deleted'})
                    self.assertEqual(error.exception.code,400)
                    with error.exception:
                        self.assertIn('새로고침',json.load(error.exception)['error'])
                with self.assertRaises(urllib.error.HTTPError) as error:request('/reset',{})
                self.assertEqual(error.exception.code,400)
                error.exception.close()
                with self.assertRaises(urllib.error.HTTPError) as error:request('/schedules/new-work',{})
                self.assertEqual(error.exception.code,400);error.exception.close()
                with request('/schedules/new-work',{'confirmed':True}) as response:self.assertEqual(json.load(response)['cancelled'],0)
                with request('/reset',{'confirmed':True}) as response:self.assertTrue(json.load(response)['reset'])
                with request('/clear-completed',{}) as response:self.assertEqual(json.load(response)['removed'],0)
            finally:context['server'].shutdown();thread.join(20)
