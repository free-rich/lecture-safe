import hashlib, json, os, shutil, subprocess, sys, tempfile, time, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from engine import Engine, Stopped

FF=os.environ.get('FFMPEG','ffmpeg'); FP=os.environ.get('FFPROBE','ffprobe')
class Safety(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory(); cls.base=Path(cls.tmp.name)
        cls.source=cls.base/'original'; cls.source.mkdir()
        cls.a=cls.source/"강의 ' test_part01.mkv"; cls.b=cls.source/"강의 ' test_part02.mkv"
        subprocess.run([FF,'-v','error','-f','lavfi','-i','testsrc2=size=320x180:rate=24','-f','lavfi','-i','sine=frequency=440:sample_rate=48000','-t','4','-c:v','libx264','-g','24','-pix_fmt','yuv420p','-c:a','aac',str(cls.a)],check=True)
        shutil.copyfile(cls.a,cls.b)
        cls.hashes={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in [cls.a,cls.b]}
    @classmethod
    def tearDownClass(cls):
        for p,h in cls.hashes.items(): assert hashlib.sha256(Path(p).read_bytes()).hexdigest()==h
        cls.tmp.cleanup()
    def setUp(self):
        self.area=self.base/('case-'+self._testMethodName); self.area.mkdir()
        self.e=Engine(self.area/'state',FF,FP); self.e.scan(self.source)
        self.out=self.area/'out'; self.out.mkdir()
    def add(self,**kw):
        return self.e.enqueue([str(self.a)],self.out,encoder='libx265',**kw)
    def run_jobs(self):
        self.e.start(); self.e.worker.join(90); self.assertFalse(self.e.worker.is_alive())
    def test_scheduled_merge_drains_existing_queue_and_restores_catalog(self):
        import threading
        from scheduling import Scheduler
        manual=self.add()
        catalog=self.e.catalog;root=self.e.input_root
        scheduler=Scheduler(self.e,threading.Lock())
        saved=scheduler.create(files=[str(self.b),str(self.a)],output=str(self.out),options={'encoder':'libx265'},custom_merge=True,auto_start=True)
        scheduler.action('run',saved['id']);scheduler.tick()
        group=scheduler.find(saved['id'])['groups'][0]
        self.assertEqual(group['status'],'review');self.assertEqual(len(self.e.jobs),1)
        scheduler.action('approve',saved['id'],group=group['id'],paths=[str(self.b.resolve()),str(self.a.resolve())],merge=True,approved=True)
        scheduler.tick();self.e.worker.join(90)
        self.assertFalse(self.e.worker.is_alive())
        self.assertEqual(manual['status'],'done')
        result=self.e.jobs[-1];self.assertEqual(result['status'],'done',result.get('error'))
        self.assertTrue(result['verified']);self.assertAlmostEqual(result['duration'],8,delta=.2)
        self.assertIs(self.e.catalog,catalog);self.assertEqual(self.e.input_root,root)
        self.assertEqual(result['schedule_origin']['schedule_id'],saved['id'])
        self.assertEqual([r['path'] for r in result['sources']],[str(self.b.resolve()),str(self.a.resolve())])

    def test_windows_rejects_mac_encoder(self):
        with patch('engine.sys.platform','win32'):
            with self.assertRaisesRegex(ValueError,'Mac 전용'):
                self.e.enqueue([str(self.a)],self.out,encoder='hevc_videotoolbox')
            job=self.e.enqueue([str(self.a)],self.out)
            self.assertEqual(job['encoder'],'libx265')
            self.assertEqual(self.e.snapshot()['platform'],'win32')
    def test_nvenc_driver_check_and_command(self):
        fake=subprocess.CompletedProcess([],0,'','')
        with patch.object(self.e,'capabilities',return_value=['hevc_nvenc']), patch('engine.subprocess.run',return_value=fake) as run:
            result=self.e.check_nvidia()
        self.assertEqual(result['status'],'passed')
        args=run.call_args.args[0]
        self.assertIn('lavfi',args); self.assertNotIn(str(self.a),args)
        self.assertEqual(args[args.index('-bf')+1],'0')
        self.assertEqual(run.call_args.kwargs['timeout'],30)
        job=self.e.enqueue([str(self.a)],self.out,encoder='hevc_nvenc',sample=[0,1])
        cmd=self.e.command(job,self.out/'test.partial')
        self.assertIn('hevc_nvenc',cmd);self.assertNotIn('-allow_sw',cmd)
        self.assertEqual(cmd[cmd.index('-bf')+1],'0')
        self.assertEqual(cmd[cmd.index('-preset')+1],'p4')
    def test_nvenc_check_failure_and_timeout(self):
        for failure in [subprocess.CompletedProcess([],1,'','Driver does not support required NVENC API'),subprocess.TimeoutExpired('ffmpeg',30)]:
            kwargs={'side_effect':failure} if isinstance(failure,Exception) else {'return_value':failure}
            with patch.object(self.e,'capabilities',return_value=['hevc_nvenc']),patch('engine.subprocess.run',**kwargs):
                result=self.e.check_nvidia()
            self.assertEqual(result['status'],'failed')
            self.assertTrue(Path(result['log']).is_file())
            self.assertIn('detail',self.e.snapshot()['nvidia_check'])
            self.assertEqual(self.e.jobs,[])
    def test_nvenc_check_missing_and_busy(self):
        with patch.object(self.e,'capabilities',return_value=[]),patch('engine.subprocess.run') as run:
            self.assertEqual(self.e.check_nvidia()['status'],'failed');run.assert_not_called()
        self.e.worker=type('Busy',(),{'is_alive':lambda self:True})()
        with self.assertRaisesRegex(ValueError,'완료 후'):self.e.check_nvidia()
    def test_scan_and_candidate(self):
        self.assertEqual(len(self.e.catalog),2); self.assertEqual(self.e.candidates[0]['sequence'],[1,2]); self.assertTrue(self.e.candidates[0]['consecutive'])
    def test_output_and_state_separation(self):
        for out in (self.source,self.source.parent):
            with self.assertRaises(ValueError): self.e.enqueue([str(self.a)],out)
        with self.assertRaises(ValueError): self.e.scan(self.area)
    def test_nested_output_and_rescan_exclusion(self):
        source=self.area/'nested-original';source.mkdir()
        shutil.copy2(self.a,source/'a.mkv');shutil.copy2(self.b,source/'b.mkv')
        self.source=source;self.a=source/'a.mkv';self.e.scan(source)
        nested=self.source/'변환'
        digest=hashlib.sha256(self.a.read_bytes()).hexdigest()
        j=self.e.enqueue([str(self.a)],nested,encoder='libx265')
        self.run_jobs();self.assertEqual(j['status'],'done',j)
        self.e.output_folders.clear()  # older queues without a registry also exclude outputs
        rows=self.e.scan(self.source)
        self.assertEqual(len(rows),2)
        self.assertEqual(hashlib.sha256(self.a.read_bytes()).hexdigest(),digest)
        other=Engine(self.area/'other-state',FF,FP)
        import json
        self.assertIn(str(nested.resolve()),json.loads(self.e.output_db.read_text(encoding="utf-8")))
        shutil.copy2(self.e.output_db,other.output_db)
        other=Engine(self.area/'other-state',FF,FP)
        self.assertEqual(len(other.scan(self.source)),2)
    def test_explicit_output_excluded_before_first_enqueue(self):
        source=self.area/'nested-original';source.mkdir()
        shutil.copy2(self.a,source/'a.mkv');shutil.copy2(self.b,source/'b.mkv')
        self.source=source;self.a=source/'a.mkv';self.e.scan(source)
        nested=self.source/'変換';nested.mkdir()
        shutil.copy2(self.a,nested/'old.mkv')
        self.assertEqual(len(self.e.scan(self.source,output=nested)),2)
        # A later output selection cannot accept an already catalogued input in it.
        fresh=self.source/'later';fresh.mkdir();copy=fresh/'original.mkv';shutil.copy2(self.a,copy)
        self.e.scan(self.source)
        with self.assertRaisesRegex(ValueError,'출력 폴더 안'):
            self.e.enqueue([str(copy)],fresh,encoder='libx265')
        if os.name!='nt':
            alias=self.area/'output-alias';alias.symlink_to(self.source,target_is_directory=True)
            with self.assertRaises(ValueError):self.e.enqueue([str(self.a)],alias)
    def test_explicit_merge_approval(self):
        with self.assertRaises(ValueError): self.e.enqueue([str(self.a),str(self.b)],self.out)
    def test_full_x265_and_report(self):
        j=self.add(); self.run_jobs(); self.assertEqual(j['status'],'done',j)
        self.assertEqual(j['verified'],'duration+streams+full_decode'); self.assertTrue(self.e.report().exists())
        self.assertEqual(Engine(self.e.root,FF,FP).jobs[0]['status'],'done')
    def test_concat_quoted_unicode(self):
        j=self.e.enqueue([str(self.a),str(self.b)],self.out,encoder='libx265',approved=True)
        self.run_jobs(); self.assertEqual(j['status'],'done',j); self.assertAlmostEqual(j['result_duration'],8.042,delta=0.4)
    def test_preview_compare_estimate(self):
        j=self.add(sample=[1,2]); self.run_jobs(); self.assertEqual(j['status'],'done',j)
        self.assertEqual(j['attempts'],1)
        self.assertGreaterEqual(j['elapsed_seconds'],j['encode_seconds']+j['validation_seconds']+j['compare_seconds'])
        estimate=self.e.estimate_selection([str(self.a)],encoder='libx265',output=self.out)
        self.assertTrue(estimate['known'])
        pending=self.add()
        self.assertTrue(pending['estimate_at_enqueue']['known'])
        self.assertAlmostEqual(pending['estimated_total_seconds'],estimate['known_seconds'])
        self.assertAlmostEqual(estimate['known_seconds'],(j['encode_seconds']+j['validation_seconds'])*j['sources'][0]['duration']/j['duration'],places=5)
        self.assertNotIn('comparison_error',j,j); self.assertTrue(0<j['ssim']<=1)
        self.assertTrue((self.e.root/(j['id']+'-source.png')).exists()); self.assertTrue(self.e.snapshot()['estimates'])
    def test_retry_preserves_processing_history(self):
        j=self.add()
        with patch.object(self.e,'run_process',side_effect=Stopped()):self.run_jobs()
        self.assertEqual(j['status'],'interrupted');first=j['elapsed_seconds']
        self.e.retry(j['id']);self.run_jobs()
        self.assertEqual(j['status'],'done');self.assertEqual(j['attempts'],2)
        self.assertGreater(j['elapsed_seconds'],first)
        self.assertEqual(len(self.e.time_history),2)
        self.assertAlmostEqual(j['elapsed_seconds'],sum(r['elapsed_seconds'] for r in self.e.time_history),places=4)
        summary=self.e.snapshot()['timing_summary']
        self.assertAlmostEqual(summary['completed_seconds'],j['elapsed_seconds'])
        self.assertGreater(j['finished_at'],j['started_at'])
    def test_trimmed_single_and_manual_approval(self):
        cuts={str(self.a):{'start':.5,'end':2.5,'approved':False}}
        with self.assertRaisesRegex(ValueError,'승인'):self.e.enqueue([str(self.a)],self.out,encoder='libx265',cuts=cuts)
        cuts[str(self.a)]['approved']=True
        self.assertEqual(self.e.estimate_selection([str(self.a)],encoder='libx265',cuts=cuts,output=self.out)['duration'],2)
        j=self.e.enqueue([str(self.a)],self.out,encoder='libx265',cuts=cuts)
        self.assertEqual(j['duration'],2);self.run_jobs()
        self.assertEqual(j['status'],'done',j);self.assertAlmostEqual(j['result_duration'],2,delta=.2)
        self.assertEqual(j['expected']['streams'][1]['codec_name'],'aac')
    def test_trimmed_merge_keeps_only_approved_ranges(self):
        cuts={str(p):{'start':.5,'end':2.5,'approved':True} for p in (self.a,self.b)}
        with self.assertRaisesRegex(ValueError,'형식을 맞춰 병합'):self.e.enqueue([str(self.a),str(self.b)],self.out,encoder='libx265',approved=True,cuts=cuts)
        j=self.e.enqueue([str(self.a),str(self.b)],self.out,encoder='libx265',approved=True,normalize=True,cuts=cuts)
        self.assertEqual(j['duration'],4);self.run_jobs()
        self.assertEqual(j['status'],'done',j);self.assertAlmostEqual(j['result_duration'],4,delta=.3)
    def test_tail_analysis_does_not_change_recordings(self):
        clip=self.area/'tail.mkv'
        subprocess.run([FF,'-v','error','-f','lavfi','-i','testsrc2=s=320x180:r=24:d=4','-f','lavfi','-i','color=c=blue:s=320x180:r=24:d=10','-f','lavfi','-i','sine=sample_rate=48000:d=4','-f','lavfi','-i','anullsrc=r=48000:cl=mono:d=10','-filter_complex','[0:v][1:v]concat=n=2:v=1:a=0[v];[2:a][3:a]concat=n=2:v=0:a=1[a]','-map','[v]','-map','[a]','-c:v','libx264','-c:a','aac',str(clip)],check=True)
        digest=hashlib.sha256(clip.read_bytes()).hexdigest()
        row=self.e.probe(clip);self.e.catalog.append(row)
        result=self.e.analyze_tail(str(clip),lookback=30,min_idle=2)
        self.assertEqual(result['status'],'done',result);self.assertTrue(result['both'],result)
        self.assertTrue(8.5<result['suggested_end']<10.5,result)
        short=self.e.analyze_tail(str(clip),lookback=5,min_idle=2)
        self.assertTrue(8.5<short['suggested_end']<10.5,short)
        self.assertLess(short['freeze_start'],5.5,short)
        self.assertEqual(hashlib.sha256(clip.read_bytes()).hexdigest(),digest)
        self.assertEqual(self.e.jobs,[])
        multi=self.area/'tail-two-audio.mkv'
        subprocess.run([FF,'-v','error','-i',str(clip),'-f','lavfi','-i','sine=sample_rate=48000:d=14','-map','0:v','-map','0:a','-map','1:a','-c','copy','-c:a:1','aac',str(multi)],check=True)
        self.e.catalog.append(self.e.probe(multi))
        result=self.e.analyze_tail(str(multi),lookback=30,min_idle=2)
        self.assertEqual(result['status'],'done',result)
        self.assertFalse(result['both']);self.assertFalse(result['all_audio_silent'])
        moving=self.e.analyze_tail(str(self.a),lookback=5,min_idle=2)
        self.assertIsNone(moving['suggested_end'],moving)
    def test_trailing_interval_accepts_keyframe_scan_end_only_near_eof(self):
        from editing import trailing_interval
        text='freeze_start: 100.0\nfreeze_duration: 900\nfreeze_end: 1004.9\n'
        self.assertIsNone(trailing_interval(text,'freeze',1011.0))
        self.assertEqual(trailing_interval(text,'freeze',1011.0,30),100.0)
        self.assertIsNone(trailing_interval(text,'freeze',1200.0,30))
    def test_selected_nvidia_gpu_reaches_ffmpeg(self):
        j=self.e.enqueue([str(self.a)],self.out,encoder='hevc_nvenc',gpu_index=1)
        cmd=self.e.command(j,self.out/'gpu.partial')
        self.assertEqual(cmd[cmd.index('-gpu')+1],'1')
        self.assertEqual(j['environment_id'],self.e.environment['id'])
        with self.assertRaises(ValueError):self.e.enqueue([str(self.a)],self.out,encoder='hevc_nvenc',gpu_index=-2)
    def test_space_guard(self):
        with patch('engine.shutil.disk_usage',return_value=type('Space',(),{'free':1})()):
            with self.assertRaisesRegex(ValueError,'공간 부족'): self.add()
    def test_full_output_drive_spills_to_most_free_alternate(self):
        alt_small=self.area/'H'/'out'; alt_big=self.area/'J'/'out'
        real=self.e.check_space
        def fake(j):
            if Path(j['output']).is_relative_to(self.out): raise ValueError('공간 부족: 예상 9 GiB / 여유 0 GiB')
            return real(j)
        with patch.object(self.e,'check_space',side_effect=fake),patch('engine.spill.alternates',return_value=[alt_small,alt_big]),patch('engine.spill.free_bytes',side_effect=lambda p:5 if 'H' in Path(p).parts[-3:] else 99):
            j=self.add()
        self.assertTrue(Path(j['output']).is_relative_to(alt_big))
        self.assertEqual(j['spilled_from'],str(self.out))
    def test_spill_fails_when_no_alternate_has_room(self):
        alt=self.area/'H'/'out'
        with patch.object(self.e,'check_space',side_effect=ValueError('공간 부족: x')),patch('engine.spill.alternates',return_value=[alt]):
            with self.assertRaisesRegex(ValueError,'공간 부족'):self.add()
        self.assertEqual(self.e.jobs,[])
    def test_removed_output_folder_is_recreated_before_start(self):
        j=self.add()
        shutil.rmtree(self.out)
        self.run_jobs()
        self.assertEqual(j['status'],'done',j.get('error'))
        self.assertTrue(Path(j['output']).exists())
    def test_source_modified_rejected(self):
        c=self.source/'change.mkv'; shutil.copy(self.a,c)
        try:
            self.e.scan(self.source); j=self.e.enqueue([str(c)],self.out,encoder='libx265'); c.write_bytes(b'changed')
            self.run_jobs(); self.assertEqual(j['status'],'failed'); self.assertIn('원본',j['error'])
        finally: c.unlink()
    def test_readable_custom_names_and_preview_match(self):
        expected=Path(self.a).stem+'.mkv'
        planned=self.e.output_names([str(self.a)],self.out)
        self.assertEqual(planned['names'],[expected])
        first=self.add();self.assertEqual(Path(first['output']).name,expected)
        second=self.add();self.assertEqual(Path(second['output']).name,Path(self.a).stem+' (2).mkv')
        custom=self.add(name_template='내 강의_{n}',name_index=7)
        self.assertEqual(Path(custom['output']).name,'내 강의_7.mkv')
        self.assertEqual(self.e.output_names([str(self.a),str(self.b)],self.out,name_template='수업_{n}')['names'],['수업_1.mkv','수업_2.mkv'])
        self.assertEqual(len(self.e.jobs),3)
        with self.assertRaises(ValueError):self.add(name_template='{bad}')
        self.assertEqual(len(self.e.jobs),3)
    def test_software_codec_roundtrips_and_prores_mov(self):
        available=self.e.capabilities()
        for encoder,codec in [('libx264','h264'),('libaom-av1','av1'),('libsvtav1','av1'),('prores_ks','prores')]:
            if encoder not in available:continue
            j=self.e.enqueue([str(self.a)],self.out,encoder=encoder,sample=[0,1])
            self.run_jobs();self.assertEqual(j['status'],'done',j)
            result=self.e.probe(j['output']);self.assertEqual(result['streams'][0]['codec_name'],codec)
            if codec=='prores':
                self.assertTrue(j['output'].endswith('.mov'))
                self.assertEqual(result['streams'][1]['codec_name'],'pcm_s16le')
                source=Path(j['output']);folder=self.area/'ten-bit-input';folder.mkdir();copied=folder/'prores.mov';shutil.copy2(source,copied)
                self.e.scan(folder);converted=self.e.enqueue([str(copied)],self.out,encoder='libx264')
                self.run_jobs();self.assertEqual(converted['status'],'done',converted)
                self.e.scan(self.source)
    def test_prores_edited_merge(self):
        j=self.e.enqueue([str(self.a),str(self.b)],self.out,encoder='prores_ks',approved=True,normalize=True,prores_profile=0,cuts={str(self.a):{'start':0,'end':1,'approved':True},str(self.b):{'start':0,'end':1,'approved':True}})
        self.run_jobs();self.assertEqual(j['status'],'done',j)
        self.assertTrue(j['output'].endswith('.mov'))
        self.assertEqual(self.e.output_names([str(self.a)],self.out,encoder='prores_ks')['names'][0].split('.')[-1],'mov')
    def test_existing_output_never_overwritten(self):
        j=self.add(); target=Path(j['output']); target.write_bytes(b'keep')
        self.run_jobs(); self.assertEqual(j['status'],'failed'); self.assertEqual(target.read_bytes(),b'keep')
    def test_incompatible_merge(self):
        row=self.e.probe(self.b); row['streams'][0]['width']=999
        with patch.object(self.e,'probe',side_effect=[self.e.probe(self.a),row]):
            with self.assertRaisesRegex(ValueError,'스트림'): self.e.enqueue([str(self.a),str(self.b)],self.out,approved=True)
    def test_bad_sample(self):
        for sample in ([0,999],[float('nan'),2],[-1,1]):
            with self.assertRaises(ValueError): self.add(sample=sample)
    def test_corrupt_input(self):
        c=self.source/'bad.mp4'; c.write_bytes(b'bad')
        try:
            self.e.scan(self.source); self.assertTrue(next(r for r in self.e.catalog if r['path']==str(c.resolve()))['error'])
        finally: c.unlink()
    def test_interrupted_state_restored(self):
        j=self.add(); j['status']='encoding'; self.e.save()
        e=Engine(self.e.root,FF,FP); self.assertEqual(e.jobs[0]['status'],'interrupted'); e.start(); e.worker.join(90); self.assertEqual(e.jobs[0]['status'],'done')
    def test_stop_resume(self):
        j=self.add(); original=self.e.command
        def slow(job,part): return original(job,part)[:1]+['-re']+original(job,part)[1:]
        with patch.object(self.e,'command',side_effect=slow):
            self.e.start(); time.sleep(.5); self.e.halt(); self.e.worker.join(15)
        self.assertEqual(j['status'],'interrupted',j); self.assertFalse(Path(j['output']).exists())
        self.run_jobs(); self.assertEqual(j['status'],'done',j)
    def test_wrong_duration_validation(self):
        j=self.add(); j['duration']=400
        with self.assertRaisesRegex(ValueError,'길이'): self.e.validate(j,self.a,self.e.root/'check.log')
    def test_105_files_and_mp4(self):
        folder=self.area/'many'; folder.mkdir()
        for i in range(104): shutil.copyfile(self.a,folder/f'lecture_{i:03d}.mkv')
        mp4=folder/'lecture_104.mp4'
        subprocess.run([FF,'-v','error','-i',str(self.a),'-c','copy',str(mp4)],check=True)
        self.e.scan(folder); self.assertEqual(len(self.e.catalog),105); self.assertTrue(all('error' not in r for r in self.e.catalog))
        j=self.e.enqueue([str(mp4)],self.out,encoder='libx265'); self.run_jobs(); self.assertEqual(j['status'],'done',j)
    def test_two_audio_tracks_subtitle(self):
        srt=self.area/'captions.srt'; srt.write_text('1\n00:00:00,000 --> 00:00:02,000\nLecture test\n')
        folder=self.area/'multi'; folder.mkdir(); video=folder/'multi.mkv'
        subprocess.run([FF,'-v','error','-i',str(self.a),'-i',str(srt),'-map','0:v','-map','0:a','-map','0:a','-map','1:s','-c','copy',str(video)],check=True)
        self.e.scan(folder); j=self.e.enqueue([str(video)],self.out,encoder='libx265'); self.run_jobs()
        self.assertEqual(j['status'],'done',j); self.assertEqual(len(self.e.probe(j['output'])['streams']),4)
    def test_truncated_output_rejected(self):
        j=self.add(); self.run_jobs(); self.assertEqual(j['status'],'done',j)
        target=Path(j['output']); data=target.read_bytes(); target.write_bytes(data[:len(data)//2])
        with self.assertRaises((ValueError,RuntimeError)): self.e.validate(j,target,self.e.root/'truncated.log')

    def test_changed_since_scan_rejected(self):
        folder=self.area/'changed'; folder.mkdir(); c=folder/'changed.mkv'; shutil.copy(self.a,c)
        self.e.scan(folder); c.write_bytes(b'not the reviewed video')
        with self.assertRaises(ValueError): self.e.enqueue([str(c)],self.out,encoder='libx265')

    def test_remove_preserves_files_and_persists(self):
        j=self.add(); result=Path(j['output']); result.write_bytes(b'preserve result')
        part=Path(j['output']+'.partial'); part.write_bytes(b'preserve partial')
        self.e.remove(j['id'])
        self.assertEqual(self.e.jobs,[]); self.assertEqual(Engine(self.e.root,FF,FP).jobs,[])
        self.assertEqual(result.read_bytes(),b'preserve result'); self.assertEqual(part.read_bytes(),b'preserve partial')
        self.assertTrue(self.a.exists()); self.assertNotIn(j['id'],self.e.report().read_text(encoding='utf-8-sig'))
    def test_remove_pending_only_keeps_completed_and_failed(self):
        a=self.add(); b=self.add(); c=self.add(); a['status']='done'; b['status']='failed'
        self.assertEqual(self.e.remove(pending_only=True)['removed'],1)
        self.assertEqual([j['id'] for j in self.e.jobs],[a['id'],b['id']])
    def test_remove_blocked_while_worker_active(self):
        j=self.add()
        with patch.object(self.e,'worker') as worker:
            worker.is_alive.return_value=True
            with self.assertRaises(ValueError): self.e.remove(j['id'])
        self.assertEqual(len(self.e.jobs),1)

    def test_normalized_mixed_fps_audio_containers(self):
        folder=self.area/'mixed';folder.mkdir();a=folder/'first.mkv';shutil.copy(self.a,a)
        b=folder/'last.mp4'
        subprocess.run([FF,'-v','error','-f','lavfi','-i','testsrc2=size=320x180:rate=30000/1001','-f','lavfi','-i','sine=sample_rate=44100','-t','3','-vf','setsar=0','-c:v','libx264','-c:a','aac','-ac','2',str(b)],check=True)
        self.e.scan(folder)
        with self.assertRaisesRegex(ValueError,'형식을 맞춰 병합'):self.e.enqueue([str(a),str(b)],self.out,encoder='libx265',approved=True)
        j=self.e.enqueue([str(a),str(b)],self.out,encoder='libx265',approved=True,normalize=True,audio_mode='stereo')
        self.run_jobs();self.assertEqual(j['status'],'done',j)
        streams=self.e.probe(j['output'])['streams'];self.assertEqual(streams[1]['channels'],2);self.assertEqual(streams[1]['sample_rate'],'48000')
        self.assertAlmostEqual(j['result_duration'],7,delta=1);self.assertFalse(Path(j['output']+'.segments').exists());self.assertFalse(list(self.out.glob('.ls-temp-*')))
    def test_cleanup_lock_does_not_fail_verified_merge(self):
        j=self.e.enqueue([str(self.a),str(self.b)],self.out,encoder='libx265',approved=True,normalize=True)
        with patch('scratch.shutil.rmtree',side_effect=PermissionError('locked')), patch('scratch.time.sleep'):
            self.run_jobs()
        self.assertEqual(j['status'],'done',j.get('error'))
        self.assertTrue(Path(j['output']).exists())
        self.assertEqual(j['verified'],'duration+streams+full_decode')
        self.assertEqual(len(j['cleanup_warnings']),1)
        self.assertTrue(list(self.out.glob('.ls-temp-*')))

    def test_normalize_failure_and_stop_remove_scratch(self):
        for error in (RuntimeError('synthetic failure'),Stopped()):
            j=self.e.enqueue([str(self.a),str(self.b)],self.out,encoder='libx265',approved=True,normalize=True)
            def fail(cmd,log,total=0):
                Path(cmd[-1]).write_bytes(b'partial segment')
                raise error
            with patch.object(self.e,'run_process',side_effect=fail):
                self.run_jobs()
            self.assertEqual(j['status'],'interrupted' if isinstance(error,Stopped) else 'failed')
            self.assertFalse(list(self.out.glob('.ls-temp-*')))
            # Do not retry the interrupted fixture in the next iteration.
            j['status']='failed'

    def test_normalize_requires_multiple_approved_sources(self):
        with self.assertRaises(ValueError):self.e.enqueue([str(self.a)],self.out,encoder='libx265',normalize=True)
        with self.assertRaises(ValueError):self.e.enqueue([str(self.a),str(self.b)],self.out,encoder='libx265',normalize=True)

    def test_audio_modes_actual_encode_and_validation(self):
        for mode,channels in [('mono',1),('stereo',2)]:
            j=self.add(audio_mode=mode);self.run_jobs();self.assertEqual(j['status'],'done',j)
            stream=self.e.probe(j['output'])['streams'][1]
            self.assertEqual(stream['channels'],channels);self.assertEqual(stream['sample_rate'],'48000')
            self.e.validate(j,Path(j['output']),self.e.root/(mode+'.log'))
    def test_invalid_audio_mode(self):
        with self.assertRaises(ValueError):self.add(audio_mode='invalid')
    def test_normalized_mono(self):
        j=self.e.enqueue([str(self.a),str(self.b)],self.out,encoder='libx265',approved=True,normalize=True,audio_mode='mono')
        self.run_jobs();self.assertEqual(j['status'],'done',j)
        self.assertEqual(self.e.probe(j['output'])['streams'][1]['channels'],1)

    def test_duplicate_source(self):
        with self.assertRaises(ValueError): self.e.enqueue([str(self.a),str(self.a)],self.out,approved=True)

if __name__=='__main__': unittest.main(verbosity=2)


def test_expected_dims_accepts_rotated_phone_clip():
    from engine import Engine
    rotated = {'width': 1920, 'height': 1080, 'side_data_list': [{'side_data_type': 'Display Matrix', 'rotation': -90}]}
    plain = {'width': 1920, 'height': 1080}
    assert (1080, 1920) in Engine.expected_dims(rotated)
    assert (1920, 1080) in Engine.expected_dims(rotated)
    assert Engine.expected_dims(plain) == {(1920, 1080)}


def test_is_portrait_uses_rotation_flag():
    from engine import Engine
    flagged = {'streams': [{'codec_type': 'video', 'width': 1920, 'height': 1080, 'side_data_list': [{'rotation': -90}]}]}
    upright = {'streams': [{'codec_type': 'video', 'width': 1080, 'height': 1920}]}
    wide = {'streams': [{'codec_type': 'video', 'width': 1920, 'height': 1080}]}
    assert Engine.is_portrait(flagged) and Engine.is_portrait(upright)
    assert not Engine.is_portrait(wide) and not Engine.is_portrait({})
