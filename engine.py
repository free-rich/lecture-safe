"""Lecture Safe: immutable-source, bounded-concurrency FFmpeg job engine (Python 3.10+)."""
from __future__ import annotations
import csv, hashlib, json, math, os, re, shutil, subprocess, sys, threading, time, uuid
from pathlib import Path
from environment import environment, storage_id
from codec_presets import SPECS, spec as codec_spec, settings as codec_settings, video_options, profiles as codec_profiles, fit_size
from naming import stem_for, allocate, occupied_names
from editing import apply_ranges, kept_duration, analyze as analyze_tail_media
import smart_compression as smart
from scratch import workspace
import pathfit
import spill
from publication import publish
from queue_runtime import QueueRuntime
import copy
from timing import profile as timing_profile, estimate as time_estimate, sum_estimates, history_index, parallel_schedule

ENCODERS = tuple(SPECS)
def process_options():
    return {'creationflags':subprocess.CREATE_NO_WINDOW} if os.name=='nt' else {}

class Stopped(Exception): pass

def atomic_json(path, value):
    tmp = path.with_suffix('.tmp')
    with tmp.open('w', encoding='utf-8') as f:
        json.dump(value, f, ensure_ascii=False, indent=2); f.flush(); os.fsync(f.fileno())
    os.replace(tmp, path)

def fingerprint(path):
    s = Path(pathfit.fit_existing(path)).stat()
    return {'size': s.st_size, 'mtime_ns': s.st_mtime_ns}

def natural(value):
    return [int(x) if x.isdigit() else x.casefold() for x in re.split(r'(\d+)', str(value))]

class Engine(QueueRuntime):
    def __init__(self, state, ffmpeg=None, ffprobe=None):
        self._init_runtime()
        self.root = Path(state).resolve(); self.root.mkdir(parents=True, exist_ok=True)
        self.ffmpeg = ffmpeg or os.environ.get('FFMPEG', 'ffmpeg')
        self.ffprobe = ffprobe or os.environ.get('FFPROBE', 'ffprobe')
        self.lock = threading.RLock(); self.stop = threading.Event(); self.worker = None
        self._load_queue_settings()
        self.encoder_checks={};self._encoder_profiles=None
        self.nvidia_check = {}; self.proc = None; self.progress = {}; self.message = ''; self.catalog = []; self.candidates = []
        self.environment=environment(self.root,self.ffmpeg)
        self.tail_db=self.root/'tail-checks.json'
        self.tail_checks=json.loads(self.tail_db.read_text(encoding='utf-8')) if self.tail_db.exists() else {}
        self.tail_batch={};self.tail_stop=threading.Event();self.tail_proc=None
        self._clock=None
        self.timing_db=self.root/'timing.json'
        self.time_history=json.loads(self.timing_db.read_text(encoding='utf-8')) if self.timing_db.exists() else []
        self.output_db=self.root/'output-folders.json'
        self.output_folders=set(json.loads(self.output_db.read_text(encoding='utf-8'))) if self.output_db.exists() else set()
        self.smart_db=self.root/'smart-cache.json'
        self.smart_cache=json.loads(self.smart_db.read_text(encoding='utf-8')) if self.smart_db.exists() else {}
        self.db = self.root / 'queue.json'
        self.jobs = json.loads(self.db.read_text(encoding='utf-8')) if self.db.exists() else []
        from completed import Completed
        self.completed=Completed(self.root/'completed-sources.json')
        recorded={r['job_id'] for r in self.time_history}
        for r in self.time_history:
            if r.get('profile'):r['profile'].setdefault('concurrency',1)
            if r.get('status') in ('encoding','validating','comparing'):
                r.update(status='interrupted',approximate=True)
        for j in self.jobs:
            if 'elapsed_seconds' not in j:
                j['elapsed_seconds']=sum(j.get(k,0) for k in ('encode_seconds','validation_seconds','compare_seconds'))
                if j['elapsed_seconds']:j['timing_approximate']=True
            if j['id'] not in recorded and j['elapsed_seconds']>0:
                self.time_history.append(dict(job_id=j['id'],elapsed_seconds=j['elapsed_seconds'],status=j['status'],approximate=True,profile=timing_profile(j),duration=j['duration'],sample=j.get('sample'),**{k:j[k] for k in ('encode_seconds','analysis_seconds','validation_seconds','compare_seconds') if k in j}))
            if j['status'] in ('encoding', 'validating'):
                j['status']='interrupted';j['timing_approximate']=True
        self.save()

    def save_smart_cache(self):
        with self.lock:atomic_json(self.smart_db,self.smart_cache)

    def save(self):
        with self.lock:
            self._update_clock()
            context=getattr(self._local,'context',None)
            if context and context.job:
                target=next(j for j in self.jobs if j['id']==context.id)
                paused=target.get('user_paused',False) if context.job.get('status')!='done' else False
                published=copy.deepcopy(context.job)
                for key in set(target)-set(published):del target[key]
                target.update(published);target['user_paused']=paused
            self.completed.capture(self.jobs)
            atomic_json(self.db, self.jobs)
            atomic_json(self.timing_db,self.time_history)

    def _update_clock(self):
        for context in [self._default_context,*list(self._active.values())]:
            c=context._clock
            if c:
                elapsed=max(0,time.monotonic()-c['start'])
                c['job']['elapsed_seconds']=c['base']+elapsed;c['entry']['elapsed_seconds']=elapsed
                target=next((j for j in self.jobs if j['id']==c['job']['id']),None)
                if target:target['elapsed_seconds']=c['base']+elapsed

    def _phase(self,phase):
        if self._clock:self._clock.update(phase=phase,phase_start=time.monotonic())
        self.progress.pop('remaining_seconds',None)

    def estimate_selection(self,paths,encoder=None,bitrate=None,crf=None,audio_mode='preserve',merge=False,normalize=False,cuts=None,gpu_index=None,output=None,preset=None,prores_profile=2):
        with self.lock:
            paths=[str(pathfit.resolve(p)) for p in paths]
            rows={r['path']:r for r in self.catalog if 'error' not in r}
            if any(p not in rows for p in paths):raise ValueError('분석한 파일을 선택하세요.')
            sources=apply_ranges([rows[p] for p in dict.fromkeys(paths)],{str(pathfit.resolve(k)):v for k,v in (cuts or {}).items()},require_approval=False)
            groups=[sources] if merge and sources else [[r] for r in sources]
            encoder=encoder or ('hevc_videotoolbox' if sys.platform=='darwin' else 'libx265')
            selected_opts=codec_settings(encoder,bitrate,crf,preset,prores_profile)
            bitrate=selected_opts['bitrate'];crf=selected_opts['crf']
            plans=[dict(sources=g,duration=sum(kept_duration(r) for r in g),encoder=encoder or ('hevc_videotoolbox' if sys.platform=='darwin' else 'libx265'),bitrate=int(bitrate),crf=int(crf),audio_mode=audio_mode,normalization=bool(merge and normalize),sample=None,environment_id=self.environment['id'],gpu_index=self.gpu_index(gpu_index) if encoder.endswith('_nvenc') else None,storage_id=storage_id(output)) for g in groups]
            for plan in plans:plan['execution_parallelism']=self.max_parallel;plan.update(codec_settings(plan['encoder'],bitrate,crf,preset,prores_profile))
            index=history_index(self.time_history)
            estimates=[time_estimate(j,index) for j in plans]
            return dict(sum_estimates(estimates),estimates=estimates,duration=sum(kept_duration(r) for r in sources))

    def job_timing(self,j,index=None):
        plan=dict(j,execution_environment_id=self.environment['id'],execution_parallelism=j.get('execution_parallelism',self.max_parallel) if j['id'] in self._active else self.max_parallel) if j['status']!='done' else j
        e=time_estimate(plan,self.time_history if index is None else index)
        result={'estimate':e,'elapsed_seconds':j.get('elapsed_seconds',0),'approximate':j.get('timing_approximate',False)}
        context=self._active.get(j['id']);clock=context._clock if context else self._default_context._clock
        active=clock and clock['job']['id']==j['id']
        if active:
            c=clock;phase=c['phase'];phase_elapsed=max(0,time.monotonic()-c['phase_start'])
            result.update(attempt_seconds=max(0,time.monotonic()-c['start']),phase=phase)
            live=(context.progress if context else self.progress).get('remaining_seconds')
            if e['known']:
                if phase=='encoding':remaining=(live if live is not None and not j.get('normalization') else max(0,e['encode_seconds']-phase_elapsed))+e['validation_seconds']+e['compare_seconds']
                elif phase=='validating':remaining=(live if live is not None else max(0,e['validation_seconds']-phase_elapsed))+e['compare_seconds']
                else:remaining=max(0,e['compare_seconds']-phase_elapsed)
                result['remaining_seconds']=remaining
            elif live is not None and phase=='validating' and not j.get('sample'):result['remaining_seconds']=live
            elif live is not None:result['stage_remaining_seconds']=live
        elif j['status'] in ('pending','interrupted') and e['known']:result['remaining_seconds']=e['total_seconds']
        return result

    def probe(self, path):
        p = subprocess.run([self.ffprobe, '-v', 'error', '-show_format', '-show_streams', '-show_data_hash', 'sha256', '-of', 'json', str(pathfit.fit_existing(path))], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=120, **process_options())
        if p.returncode: raise ValueError(p.stderr[-3000:])
        d = json.loads(p.stdout)
        duration = float(d.get('format', {}).get('duration', 0))
        if not math.isfinite(duration) or duration <= 0: raise ValueError('유효한 전체 길이가 없습니다.')
        if not any(s['codec_type'] == 'video' and not s.get('disposition', {}).get('attached_pic') for s in d['streams']): raise ValueError('영상 스트림이 없습니다.')
        return {'source_device':str(Path(pathfit.fit_existing(path)).stat().st_dev),'path': str(pathfit.resolve(path)), 'duration': duration, 'streams': d['streams'], **fingerprint(path)}

    def capabilities(self):
        p = subprocess.run([self.ffmpeg, '-hide_banner', '-encoders'], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=20, **process_options())
        if p.returncode: raise ValueError(p.stderr)
        return [e for e in ENCODERS if re.search(r'\b'+(codec_spec(e)['ffmpeg'] or e)+r'\b', p.stdout)]

    @staticmethod
    def nvenc_options():
        # Pascal (GTX 1050) supports HEVC but not HEVC B frames.
        return ['-preset','p4','-bf','0']

    @staticmethod
    def gpu_index(value):
        if value in (None,'','auto'):return None
        index=int(value)
        if index<0 or index>31:raise ValueError('유효한 NVIDIA GPU 번호를 선택하세요.')
        return index

    def check_nvidia(self,gpu_index=None):
        """Exercise the actual driver/encoder using generated frames, never user media."""
        gpu_index=self.gpu_index(gpu_index)
        with self.lock:
            if self.worker and self.worker.is_alive():raise ValueError('인코딩 완료 후 NVIDIA 검사를 실행하세요.')
            self.nvidia_check={'status':'checking'}
        log=self.root/'nvidia-check.log'
        result={'log':str(log),'completed':time.time(),'gpu_index':gpu_index}
        command=[self.ffmpeg,'-hide_banner','-nostdin','-loglevel','warning','-f','lavfi','-i','color=c=black:s=1280x720:r=30','-frames:v','12','-an','-c:v','hevc_nvenc','-pix_fmt','yuv420p','-b:v','2500k',*self.nvenc_options(),*(['-gpu',str(gpu_index)] if gpu_index is not None else []),'-f','null','-']
        try:
            if 'hevc_nvenc' not in self.capabilities():raise ValueError('현재 FFmpeg에 hevc_nvenc 인코더가 없습니다.')
            p=subprocess.run(command,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=30,**process_options())
            if p.returncode:raise RuntimeError(p.stderr[-6000:] or 'NVENC initialization failed')
            log.write_text('COMMAND '+json.dumps(command,ensure_ascii=False)+'\n'+p.stderr,encoding='utf-8')
            result.update(status='passed',message='NVIDIA HEVC 사용 가능 · 인코더를 NVIDIA NVENC로 선택했습니다. 실제 영상 미리보기로 화질·속도를 확인하세요.')
        except Exception as error:
            log.write_text('COMMAND '+json.dumps(command,ensure_ascii=False)+'\n'+str(error),encoding='utf-8')
            result.update(status='failed',message='NVIDIA HEVC 사용 불가 · NVIDIA 그래픽 드라이버와 GPU 지원 여부를 확인하세요. libx265 또는 Intel QSV를 사용할 수 있습니다.',detail=str(error)[-6000:])
        with self.lock:self.nvidia_check=result
        return result

    def encoder_profiles(self):
        if self._encoder_profiles is None:self._encoder_profiles=codec_profiles(self.capabilities())
        return self._encoder_profiles

    def check_encoder(self,encoder,gpu_index=None,prores_profile=2):
        selected=codec_spec(encoder)
        if selected['platform'] not in ('all',sys.platform):raise ValueError('현재 OS 전용 인코더가 아닙니다.')
        if self.worker and self.worker.is_alive():raise ValueError('진행 중 작업 완료 후 사용 검사를 실행하세요.')
        settings=codec_settings(encoder,prores_profile=prores_profile)
        gpu=self.gpu_index(gpu_index) if encoder.endswith('_nvenc') else None
        result={'status':'checking','gpu_index':gpu,'prores_profile':settings['prores_profile']};self.encoder_checks[encoder]=result
        command=[self.ffmpeg,'-hide_banner','-nostdin','-v','error','-f','lavfi','-i','color=s=640x360:r=24','-frames:v','2','-an',*video_options(dict(settings,encoder=encoder,gpu_index=gpu)),'-f','null','-']
        try:
            if not self.encoder_profiles()[encoder]['available']:raise ValueError('이 FFmpeg/OS에 포함되지 않은 인코더입니다.')
            p=subprocess.run(command,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=45,**process_options())
            if p.returncode:raise ValueError(p.stderr[-4000:])
            result.update(status='passed',message=selected['label']+' 사용 가능')
        except Exception as error:result.update(status='failed',message=selected['label']+' 사용 불가 · 다른 인코더를 선택하세요.',detail=str(error)[-4000:])
        self.encoder_checks[encoder]=result
        return result

    def analyze_tail(self,path,lookback=600,min_idle=60,_batch=False):
        path=str(pathfit.resolve(path))
        row=next((r for r in self.catalog if r['path']==path and 'error' not in r),None)
        if row is None:raise ValueError('분석한 파일만 검사할 수 있습니다.')
        lookback=float(lookback);min_idle=float(min_idle)
        if not 5<=lookback<=14400 or not 2<=min_idle<=600:raise ValueError('검사 범위 5초–4시간, 최소 지속 2–600초')
        if self.worker and self.worker.is_alive():raise ValueError('인코딩 완료 후 끝부분 검사를 실행하세요.')
        if not _batch:self.tail_stop.clear()
        self.tail_checks[path]={'status':'checking','phase':'준비','percent':0}
        def update(phase,percent):self.tail_checks[path].update(phase=phase,percent=percent)
        def register(proc):self.tail_proc=proc
        try:
            if fingerprint(path)!={k:row[k] for k in ('size','mtime_ns')}:raise ValueError('원본이 변경되었습니다. 다시 분석하세요.')
            result=analyze_tail_media(self.ffmpeg,row,lookback,min_idle,self.root/('tail-'+hashlib.sha256(path.encode()).hexdigest()[:12]+'.log'),self.tail_stop,update,register)
            if fingerprint(path)!={k:row[k] for k in ('size','mtime_ns')}:raise ValueError('검사 중 원본 변경 감지')
            self.tail_checks[path]=dict(result,status='done',fingerprint=fingerprint(path),lookback=lookback,min_idle=min_idle,version=3)
        except Exception as error:self.tail_checks[path]={'status':'failed','error':str(error)}
        finally:
            self.tail_proc=None
            atomic_json(self.tail_db,self.tail_checks)
        return self.tail_checks[path]

    def analyze_tails(self,paths,lookback=600,min_idle=60,auto_apply=False,unchecked_only=True):
        if not isinstance(paths,list) or not paths:raise ValueError('검사할 파일을 선택하세요.')
        paths=list(dict.fromkeys(str(pathfit.resolve(p)) for p in paths))
        rows={r['path']:r for r in self.catalog if 'error' not in r}
        if any(p not in rows for p in paths):raise ValueError('분석한 파일만 검사할 수 있습니다.')
        lookback=float(lookback);min_idle=float(min_idle)
        if not 5<=lookback<=14400 or not 2<=min_idle<=600:raise ValueError('검사 설정 범위를 확인하세요.')
        if self.worker and self.worker.is_alive():raise ValueError('인코딩 완료 후 검사하세요.')
        self.tail_stop.clear()
        batch={'id':__import__('uuid').uuid4().hex,'status':'running','total':len(paths),'completed':0,'cached':0,'failed':0,'auto_apply':auto_apply is True,'cuts':{},'review':0,'no_candidate':0}
        self.tail_batch=batch
        try:
            for path in paths:
                if self.tail_stop.is_set():break
                batch['current']=path
                result=self.tail_checks.get(path,{})
                reusable=(unchecked_only and result.get('status')=='done' and result.get('version')==3 and result.get('fingerprint')==fingerprint(path) and result.get('lookback')==lookback and result.get('min_idle')==min_idle)
                if reusable:batch['cached']+=1
                else:result=self.analyze_tail(path,lookback,min_idle,_batch=True)
                if self.tail_stop.is_set():break
                batch['completed']+=1
                if result.get('status')!='done':batch['failed']+=1;continue
                end=result.get('suggested_end')
                eligible=(end is not None and result.get('both') and result.get('all_audio_silent') and min_idle>=60 and end>=60 and rows[path]['duration']-end>=55)
                result['auto_eligible']=eligible
                if eligible:
                    batch['cuts'][path]={'start':0,'end':end,'approved':auto_apply is True,'automatic':True}
                elif end is not None:batch['review']+=1
                else:batch['no_candidate']+=1
            batch['status']='stopped' if self.tail_stop.is_set() else 'done'
        except Exception as error:batch.update(status='failed',error=str(error))
        finally:atomic_json(self.tail_db,self.tail_checks)
        return batch

    def stop_tail(self):
        self.tail_stop.set()
        proc=self.tail_proc
        if proc:self.terminate(proc)

    def remember_output(self, out):
        with self.lock:
            self.output_folders.add(str(out))
            atomic_json(self.output_db,sorted(self.output_folders))

    def validate_output(self, out, inp):
        if out==inp or inp.is_relative_to(out):raise ValueError('출력은 입력과 같은 폴더 또는 입력의 상위 폴더로 지정할 수 없습니다. 입력 안의 별도 변환 하위 폴더는 가능합니다.')
        if out==self.root or out.is_relative_to(self.root) or self.root.is_relative_to(out):raise ValueError('출력과 작업 상태 폴더는 분리하세요.')

    def remove_catalog(self,paths):
        if not isinstance(paths,list) or not all(isinstance(p,str) for p in paths):raise ValueError('목록에서 제거할 파일을 선택하세요.')
        with self.lock:
            remove=set(paths);before=len(self.catalog)
            self.catalog=[r for r in self.catalog if r['path'] not in remove]
            visible={r['path'] for r in self.catalog}
            self.candidates=[c for c in self.candidates if all(p in visible for p in c['paths'])]
            count=before-len(self.catalog)
            self.message=f'분석 목록에서 {count}개 제거 · 원본과 대기열은 유지됩니다. 다시 분석하면 표시됩니다.'
            return {'removed':count}

    def scan(self, folder, output=None, exclude_completed=False):
        if not isinstance(exclude_completed,bool):raise ValueError('완료 파일 제외 옵션을 확인하세요.')
        if not str(folder).strip(): raise ValueError('입력 폴더를 지정하세요.')
        folder = Path(folder).expanduser(); Path(pathfit.fit_existing(folder)).resolve(strict=True); folder = pathfit.resolve(folder)
        if not folder.is_dir(): raise ValueError('입력 폴더를 지정하세요.')
        if self.root == folder or self.root.is_relative_to(folder) or folder.is_relative_to(self.root): raise ValueError('작업 상태 폴더와 입력 폴더도 분리해야 합니다.')
        if output and str(output).strip():
            out=pathfit.resolve(Path(output).expanduser())
            self.validate_output(out,folder)
            self.remember_output(out)
        exclusions={pathfit.resolve(p) for p in self.output_folders}
        exclusions.update(pathfit.resolve(j['output']).parent for j in self.jobs)
        exclusions={p for p in exclusions if p!=folder and p.is_relative_to(folder)}
        def excluded(p):
            resolved=pathfit.resolve(p)
            return any(resolved==out or resolved.is_relative_to(out) for out in exclusions)
        files=[]
        for parent,dirs,names in os.walk(folder,followlinks=False):
            dirs[:]=[d for d in dirs if not excluded(Path(parent)/d)]
            files.extend(Path(parent)/name for name in names if not excluded(Path(parent)/name))
        rows = [];skipped_completed=0
        for p in sorted(files, key=natural):
            if p.suffix.lower() not in ('.mp4', '.mkv', '.mov', '.webm', '.flv', '.ts', '.m4v') or not p.is_file(): continue
            if exclude_completed and self.completed.matches(p):
                skipped_completed+=1;continue
            try: rows.append(self.probe(p))
            except Exception as e: rows.append({'path': str(p), 'error': str(e)})
            self.message = f'분석 {len(rows)}개: {p.name}'
        groups = {}
        for r in rows:
            if 'error' in r: continue
            p = Path(r['path'])
            m = re.match(r'^(.*?)(?:[ _.-](?:part|split|segment)?[ _.-]*)(\d+)$', p.stem, re.I)
            if m: groups.setdefault((str(p.parent), m[1]), []).append((int(m[2]), r))
        candidates = []
        for (_, name), parts in groups.items():
            if len(parts) < 2: continue
            parts.sort(key=lambda x:x[0]); nums = [n for n, r in parts]
            candidates.append({'name':name, 'paths':[r['path'] for n,r in parts], 'sequence':nums,
                'consecutive':len(set(nums)) == len(nums) and nums == list(range(nums[0],nums[0]+len(nums))),
                'near_2048mb': [abs(r['size']-2048*1024**2) < 64*1024**2 for n,r in parts[:-1]],
                'warning':'파일명/크기는 단서일 뿐입니다. 실제 강의 연속성과 누락 여부를 직접 확인하세요.'})
        with self.lock:
            self.input_root = folder; self.catalog = rows; self.candidates = candidates
        self.message = f'분석 완료: {len(rows)}개 · 검증 완료 원본 {skipped_completed}개 제외 · 출력 하위 폴더 {len(exclusions)}개 제외'+(' · '+', '.join(str(p) for p in sorted(exclusions)) if exclusions else '')
        return rows

    @staticmethod
    def signature(row):
        keys = ('codec_type','codec_name','profile','width','height','pix_fmt','r_frame_rate','time_base','sample_rate','channels','channel_layout','extradata_hash')
        return [tuple(s.get(k) for k in keys) for s in row['streams']]

    def output_names(self,paths,output,name_template='{name}',merge=False,encoder=None):
        with self.lock:
            if not paths or len(paths)!=len(set(paths)):raise ValueError('파일을 선택하세요.')
            out=pathfit.resolve(Path(output).expanduser())
            if not str(output).strip():raise ValueError('출력 폴더를 지정하세요.')
            inp=getattr(self,'input_root',None)
            if inp is None:raise ValueError('먼저 입력 폴더를 분석하세요.')
            self.validate_output(out,inp)
            allowed={r['path'] for r in self.catalog if 'error' not in r}
            resolved=[str(pathfit.resolve(p)) for p in paths]
            if any(p not in allowed for p in resolved):raise ValueError('분석한 파일만 선택하세요.')
            reserved=[Path(j['output']) for j in self.jobs]
            extension=codec_spec(encoder or 'libx265')['extension']
            occupied=occupied_names(out,reserved)
            names=[]
            for i,p in enumerate(resolved[:1] if merge else resolved,1):
                target=allocate(out,stem_for(p,name_template,i,'병합' if merge else '압축',extension),reserved,occupied,extension)
                reserved.append(target);names.append(target.name)
            return {'names':names[:10],'count':len(names),'truncated':len(names)>10}

    def enqueue(self, paths, output, encoder=None, bitrate=None, crf=None, approved=False, sample=None, normalize=False, audio_mode="preserve", cuts=None, gpu_index=None, name_template="{name}", name_index=1,preset=None,prores_profile=2,schedule_origin=None,strategy="manual",smart_quality="text"):
        with self.lock:
            if strategy not in ('manual','smart','copy') or smart_quality not in smart.TIERS:raise ValueError('압축 방식/화질 기준을 확인하세요.')
            if strategy!='manual' and encoder and encoder not in smart.SUPPORTED:raise ValueError('자동 모드는 HEVC 인코더를 선택하세요. 다른 코덱은 수동 모드를 사용하세요.')
            if strategy=='copy' and (sample or audio_mode!='preserve' or any(float((c or {}).get('start',0))!=0 for c in (cuts or {}).values())):raise ValueError('원본 스트림 유지는 원본 오디오와 끝부분 자르기만 지원합니다.')
            if audio_mode not in ('preserve','stereo','mono'): raise ValueError('사운드는 원본 유지, 스테레오 또는 모노를 선택하세요.')
            encoder = encoder or ('hevc_videotoolbox' if sys.platform=='darwin' else 'libx265')
            if 'videotoolbox' in encoder and sys.platform!='darwin':
                raise ValueError('VideoToolbox는 Mac 전용입니다. Windows에서는 libx265 또는 hevc_qsv를 선택하고 작업을 새로 추가하세요.')
            if encoder not in ENCODERS: raise ValueError('지원하지 않는 인코더')
            selected=codec_spec(encoder);opts=codec_settings(encoder,bitrate,crf,preset,prores_profile)
            bitrate=opts['bitrate'];crf=opts['crf']
            if not paths or len(paths) != len(set(paths)): raise ValueError('빈 목록 또는 중복 파일')
            if len(paths)>1 and approved is not True: raise ValueError('순서를 확인하고 병합을 수동 승인해야 합니다.')
            if not str(output).strip(): raise ValueError('출력 폴더를 지정하세요.')
            out = pathfit.resolve(Path(output).expanduser()); inp = getattr(self, 'input_root', None)
            if inp is None: raise ValueError('먼저 입력 폴더를 분석하세요.')
            self.validate_output(out,inp)
            allowed = {r['path']:r for r in self.catalog if 'error' not in r}
            resolved = [(Path(pathfit.fit_existing(p)).resolve(strict=True), str(pathfit.resolve(p)))[1] for p in paths]
            if any(p not in allowed for p in resolved): raise ValueError('분석한 파일만 추가할 수 있습니다.')
            if any(Path(p).is_relative_to(out) for p in resolved):raise ValueError('출력 폴더 안의 파일은 입력으로 추가할 수 없습니다. 출력 폴더를 지정한 뒤 다시 분석하세요.')
            if sample and cuts:raise ValueError('미리보기는 원본 시각 기준입니다. 구간 편집 설정을 함께 보내지 마세요.')
            rows = apply_ranges([self.probe(p) for p in resolved],{str(pathfit.resolve(k)):v for k,v in (cuts or {}).items()})
            trimmed=any('trim_start' in r for r in rows)
            if trimmed and any(any(t['codec_type'] not in ('video','audio') for t in r['streams']) for r in rows):raise ValueError('구간 편집은 영상/오디오 구성만 지원합니다. 자막/첨부 트랙이 있는 원본은 별도 보존하세요.')
            prefix_copy=(strategy in ('smart','copy') and smart.can_copy(self,dict(sources=rows,audio_mode=audio_mode,strategy=strategy)))
            if trimmed and len(rows)>1 and not normalize and not prefix_copy:raise ValueError('구간을 편집해 병합하려면 ‘형식을 맞춰 병합’을 명시적으로 체크하세요.')
            if any(any(r[k] != allowed[r['path']][k] for k in ('size','mtime_ns')) for r in rows): raise ValueError('분석 이후 원본이 변경되었습니다. 다시 분석하세요.')
            if any(any(c in p for c in '\n\r\x00') for p in resolved): raise ValueError('줄바꿈이 포함된 경로는 지원하지 않습니다.')
            if len(rows)>1 and not normalize and any(self.signature(r) != self.signature(rows[0]) for r in rows[1:]): raise ValueError('스트림의 FPS·오디오 채널·코덱·시간기준이 다릅니다. 병합 설정에서 ‘형식을 맞춰 병합’을 선택하세요. 영상·오디오를 동일 형식으로 변환합니다.')
            normalization = None
            expected = None
            if normalize:
                if len(rows)<2 or sample: raise ValueError('형식 통일은 두 파일 이상의 전체 병합에만 적용합니다.')
                from fractions import Fraction
                first = next(s for s in rows[0]['streams'] if s['codec_type']=='video')
                fps = str(Fraction(first.get('avg_frame_rate') or first['r_frame_rate']))
                if not 0 < float(Fraction(fps)) <= 240: raise ValueError('유효한 프레임률이 필요합니다.')
                for r in rows:
                    if [s['codec_type'] for s in r['streams']] != ['video','audio']: raise ValueError('형식 통일 병합은 영상 1개 + 오디오 1개 구성만 지원합니다. 자막/추가 트랙은 별도 보존이 필요합니다.')
                    v = r['streams'][0]
                    if (v['width'],v['height']) != (first['width'],first['height']): raise ValueError('해상도가 다른 파일은 형식 통일 병합에서 지원하지 않습니다.')
                sar=first.get('sample_aspect_ratio') or '1:1'
                if sar in ('0:1','N/A'): sar='1:1'
                channels = {'mono':1,'stereo':2}.get(audio_mode, rows[0]['streams'][1].get('channels'))
                if audio_mode=='preserve' and (channels not in (1,2) or any(r['streams'][1].get('channels')!=channels for r in rows)): raise ValueError('원본 오디오 채널 구성이 다릅니다. 사운드를 스테레오 또는 모노로 선택해 형식을 통일하세요.')
                normalization={'sar':sar.replace(':','/'),'fps':fps,'sample_rate':48000,'channels':channels,'audio_codec':'aac'}
                expected=json.loads(json.dumps(rows[0]))
                expected['streams'][1].update(codec_name='aac',sample_rate='48000',channels=channels,channel_layout='mono' if channels==1 else 'stereo')
            if any(s['codec_type'] not in ('video','audio','subtitle','attachment') for s in rows[0]['streams']): raise ValueError('데이터 스트림은 지원하지 않습니다. 별도 보존이 필요합니다.')
            if sum(s['codec_type']=='video' for s in rows[0]['streams']) != 1: raise ValueError('단일 영상 스트림만 지원합니다.')
            if any(s.get('color_transfer') in ('smpte2084','arib-std-b67')  for r in rows for s in r['streams'] if s['codec_type']=='video'): raise ValueError('HDR 원본은 자동 색 변환 없이 처리할 수 없습니다. 원본을 보존하세요.')
            if audio_mode!='preserve':
                expected = expected or json.loads(json.dumps(rows[0]))
                for stream in expected['streams']:
                    if stream['codec_type']=='audio': stream.update(codec_name='aac',sample_rate='48000',channels=1 if audio_mode=='mono' else 2,channel_layout='mono' if audio_mode=='mono' else 'stereo')
            if trimmed and not normalize:
                expected=expected or json.loads(json.dumps(rows[0]))
                for stream in expected['streams']:
                    if stream['codec_type']=='audio':stream['codec_name']='aac'
            if selected['codec']=='prores':
                if any(any(t['codec_type'] not in ('video','audio') for t in r['streams']) for r in rows):raise ValueError('ProRes MOV는 영상/오디오만 지원합니다. 자막/첨부를 보존하려면 다른 코덱을 선택하세요.')
                expected=expected or json.loads(json.dumps(rows[0]))
                for stream in expected['streams']:
                    if stream['codec_type']=='audio':stream['codec_name']='pcm_s16le'
            scale_to=None
            if selected.get('max_size') and strategy=='manual':
                sizes={(v['width'],v['height']) for r in rows for v in r['streams'] if v['codec_type']=='video'}
                fitted={tuple(fit_size(w,h,selected['max_size']) or (w,h)) for w,h in sizes}
                if len(fitted)>1:raise ValueError('해상도가 다른 파일은 1080p 제한 병합에서 함께 처리할 수 없습니다. 개별로 압축하세요.')
                if fitted!=sizes:
                    scale_to=list(next(iter(fitted)))
                    expected=expected or json.loads(json.dumps(rows[0]))
                    for stream in expected['streams']:
                        if stream['codec_type']=='video':stream.update(width=scale_to[0],height=scale_to[1])
            duration = sum(kept_duration(r) for r in rows)
            if sample:
                if len(rows)!=1: raise ValueError('미리보기는 대표 파일 한 개를 선택하세요.')
                start, length = map(float, sample)
                if not all(map(math.isfinite,(start,length))) or start<0 or not 1<=length<=300 or start+length>duration: raise ValueError('미리보기 범위가 영상 길이를 벗어납니다 (1–300초).')
                duration = length; sample = [start,length]
            out = pathfit.make_dirs(out)
            jid = uuid.uuid4().hex[:12]
            stem=stem_for(resolved[0],name_template,name_index,'미리보기' if sample else '병합' if len(rows)>1 else '압축',selected['extension'])
            target=allocate(out,stem,[Path(k['output']) for k in self.jobs],extension=selected['extension'])
            j = {'id':jid,'input_root':str(inp),'sources':rows,'output':str(target),'encoder':encoder,'audio_mode':audio_mode,'bitrate':bitrate,'crf':crf,'approved':approved,'normalization':normalization,'expected':expected,'sample':sample,'duration':duration,'status':'pending','created':time.time(),'environment_id':self.environment['id'],'gpu_index':self.gpu_index(gpu_index) if encoder.endswith('_nvenc') else None,'storage_id':storage_id(output)}
            if schedule_origin is not None:j['schedule_origin']=json.loads(json.dumps(schedule_origin))
            j.update(strategy=strategy,smart_quality=smart_quality)
            if scale_to:j['scale_to']=scale_to
            j.update(opts);j['codec']=selected['codec'];j['container']=selected['container']
            j['name_template']=name_template;j['name_index']=name_index
            j['execution_parallelism']=self.max_parallel
            j['estimate_at_enqueue']=time_estimate(j,self.time_history)
            if j['estimate_at_enqueue']['known']:j['estimated_total_seconds']=j['estimate_at_enqueue']['total_seconds']
            try:
                space = self._space_for(j, out)
            except ValueError as full:
                if sample or '공간' not in str(full): raise
                space = None
                for alt in spill.by_free_space(spill.alternates(out, getattr(self,'spill_drives',spill.DEFAULT_DRIVES))):
                    try:
                        alt_out = pathfit.make_dirs(alt)
                        j['output'] = str(allocate(alt_out, stem, [Path(k['output']) for k in self.jobs], extension=selected['extension']))
                        space = self._space_for(j, alt_out)
                    except (ValueError, OSError):
                        continue
                    j['spilled_from'] = str(out); out = alt_out
                    break
                if space is None:
                    j['output'] = str(target)
                    raise full
            j['space_estimate'] = space
            j['log'] = str(self.root/(jid+'.log'))
            self.remember_output(out)
            self.jobs.append(j); self.save()
            if self.queue_automatic:self._ensure_dispatch()
            return j

    def estimate_bytes(self,j):
        # CRF has no fixed bitrate: reserve twice source bytes, never promise compression.
        if j.get('strategy','manual')!='manual':
            if smart.can_copy(self,j) and (j['strategy']=='copy' or all(smart.compact(r) for r in j['sources'])):return int(smart.source_budget(j)*1.05)
            scale=j['duration']/sum(kept_duration(r) for r in j['sources'])
            return (2 if j.get('normalization') else 1)*max(64*1024**2,int(smart.source_budget(j)*scale*2))
        factor = 2 if j.get('normalization') else 1
        selected=codec_spec(j['encoder'])
        if selected['codec']=='prores':
            from fractions import Fraction
            video=next(s for s in j['sources'][0]['streams'] if s['codec_type']=='video')
            fps=float(Fraction(video.get('avg_frame_rate') or video['r_frame_rate']))
            rate=[45,102,147,220,330,500][j.get('prores_profile',2)]*1e6*video['width']*video['height']/(1920*1080)*fps/30
            return factor*max(64*1024**2,int(j['duration']*(rate+10000000)/8*1.5))
        if selected['kind'] in ('cq','vtq'): return factor*max(64*1024**2,int(sum(r['size'] for r in j['sources']) * (j['duration']/sum(r['duration'] for r in j['sources'])) * 1.25))
        if selected['kind']=='crf': return factor*max(64*1024**2,int(sum(r['size'] for r in j['sources']) * (j['duration']/sum(r['duration'] for r in j['sources'])) * 2))
        audio = sum(float(s.get('bit_rate') or 256000) for s in j['sources'][0]['streams'] if s['codec_type']=='audio')
        return factor*max(int(j['duration']*(j['bitrate']*1000+audio)/8*1.3), int(sum(r['size'] for r in j['sources'])*j['duration']/sum(r['duration'] for r in j['sources'])*2))

    def _space_for(self, j, out):
        """Free-space check for one job and for the queue already reserved on the same disk."""
        space = self.check_space(j)
        device = Path(out).stat().st_dev
        reserved = sum(self.estimate_bytes(k) for k in self.jobs if k['status'] in ('pending','interrupted','encoding','validating') and pathfit.device_of(Path(k['output']).parent) == device)
        if space['free'] < space['reserved_estimate'] + reserved: raise ValueError('동일 디스크의 전체 대기열을 위한 저장공간이 부족합니다.')
        return space

    def check_space(self,j):
        free = shutil.disk_usage(pathfit.fit_existing(Path(j['output']).parent)).free
        need = self.estimate_bytes(j)+1024**3
        if free < need: raise ValueError(f'공간 부족: 예상 {need/1024**3:.2f} GiB / 여유 {free/1024**3:.2f} GiB')
        return {'free':free,'reserved_estimate':need}

    def input_args(self,j):
        if len(j['sources'])==1: return ['-i',j['sources'][0]['path']]
        manifest = self.root/(j['id']+'.ffconcat')
        text = 'ffconcat version 1.0\n'
        copy_cut = j.get('smart',{}).get('action')=='copy'
        for r in j['sources']:
            escaped = r['path'].replace('\\','/').replace("'", "'\\''")
            if copy_cut and 'trim_end' in r:
                # Approved tail cut without transcoding: cut inside the concat step so every input keeps its original container/time base.
                text += f"file '{escaped}'\nduration {kept_duration(r):.9f}\noutpoint {r['trim_end']:.9f}\n"
            else:
                text += f"file '{escaped}'\nduration {r['duration']:.9f}\n"
        manifest.write_text(text, encoding='utf-8')
        return ['-f','concat','-safe','0','-i',str(manifest)]

    def command(self,j,part):
        cmd = [self.ffmpeg,'-hide_banner','-nostdin','-n','-loglevel','warning']
        cut=j['sources'][0] if len(j['sources'])==1 and not j['sample'] and 'trim_start' in j['sources'][0] else None
        if codec_spec(j['encoder']).get('hwaccel') and j.get('smart',{}).get('action')!='copy':cmd += ['-hwaccel',codec_spec(j['encoder'])['hwaccel']]
        if j['sample']: cmd += ['-ss',str(j['sample'][0])]
        elif cut:cmd += ['-ss',str(cut['trim_start'])]
        cmd += self.input_args(j)
        if j['sample']: cmd += ['-t',str(j['sample'][1])]
        elif cut:cmd += ['-t',str(kept_duration(cut))]
        if j.get('smart',{}).get('action')=='copy':
            return cmd+['-map','0','-map_metadata','0','-map_chapters','0','-c','copy','-progress','pipe:1','-nostats','-f','matroska',str(part)]
        cmd += ['-map','0:v:0' if j.get('smart_trial') else '0','-map_metadata','0','-map_chapters','-1' if j.get('smart_trial') else '0','-c','copy',*video_options(j)]
        scale=('scale='+str(j['scale_to'][0])+':'+str(j['scale_to'][1])+':flags=lanczos') if j.get('scale_to') else None
        if j.get('smart_rate') and j.get('sample') and not j.get('_normalize_part'):cmd+=['-vf','setpts=PTS-STARTPTS'+(','+scale if scale else ''),'-fps_mode','passthrough'];scale=None
        if scale and not j.get('_normalize_part'):cmd+=['-vf',scale]
        if (j['sample'] and not j.get('smart_trial')) or cut: cmd += ['-c:a','aac','-b:a','192k']
        if j.get('audio_mode') in ('mono','stereo'):
            cmd += ['-c:a','aac','-b:a','96k' if j['audio_mode']=='mono' else '192k','-ar','48000','-ac','1' if j['audio_mode']=='mono' else '2']
        if j.get('_normalize_part'):
            n=j['normalization']
            cmd += ['-vf','setpts=PTS-STARTPTS,'+(scale+',' if scale else '')+'setsar='+n.get('sar','1/1')+',fps='+n['fps'],'-r',n['fps'],'-c:a','aac','-b:a','96k' if n['channels']==1 else '192k','-ar',str(n['sample_rate']),'-ac',str(n['channels']),'-af','aresample=async=1:first_pts=0','-color_primaries','bt709','-color_trc','bt709','-colorspace','bt709','-color_range','tv']
        if codec_spec(j['encoder'])['codec']=='prores':cmd+=['-c:a','pcm_s16le']
        container=codec_spec(j['encoder'])['container']
        if container=='mov':cmd+=['-movflags','+faststart']
        return cmd+['-progress','pipe:1','-nostats','-f',container,str(part)]

    def normalized_merge(self,j,part,log):
        with workspace(j,log) as directory:
            normalized=[]
            for i,source in enumerate(j['sources']):
                if self.stop.is_set():raise Stopped()
                clip=directory/(str(i)+'.'+codec_spec(j['encoder'])['extension'])
                if clip.exists():clip.unlink()
                sub=dict(j,sources=[source],sample=None,_normalize_part=True,duration=kept_duration(source))
                self.progress.update(stage=f'형식 통일 {i+1}/{len(j["sources"])}',percent=0)
                self.run_process(self.command(sub,clip),log,kept_duration(source))
                normalized.append(self.probe(clip))
            if any(self.signature(r)!=self.signature(normalized[0]) for r in normalized[1:]):
                raise ValueError('형식을 통일한 중간 파일의 스트림이 일치하지 않아 병합을 중단했습니다.')
            merge=dict(j,sources=normalized)
            self.progress.update(stage='통일된 파일 병합',percent=0)
            self.run_process([self.ffmpeg,'-hide_banner','-nostdin','-n','-v','warning',*self.input_args(merge),'-map','0','-c','copy','-progress','pipe:1','-nostats','-f',codec_spec(j['encoder'])['container'],str(part)],log,j['duration'])

    def run_process(self,cmd,log,total=0):
        with log.open('a', encoding='utf-8') as err:
            err.write('\nCOMMAND '+json.dumps(cmd,ensure_ascii=False)+'\n'); err.flush()
            with self.lock:
                if self.stop.is_set(): raise Stopped()
                p = subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=err,text=True,encoding='utf-8',errors='replace',**process_options())
                self.proc = p
                if getattr(self,'_frozen',False):
                    from suspend import suspend_process; suspend_process(p.pid)
            values = {};process_started=time.monotonic();checkpoint=process_started
            # Watchdog: -progress prints about twice a second even for slow work, so minutes of silence mean
            # the encoder or decoder is hung (seen once on NVENC at 99.9% for 4 hours, blocking the whole queue).
            # Time spent frozen by the whole-queue pause or waiting for a stop does not count.
            stall=threading.Event();alive=[time.monotonic()];done=threading.Event()
            limit=self.stall_seconds()
            def watchdog():
                while not done.wait(min(5,max(.05,limit/4))):
                    now=time.monotonic()
                    if getattr(self,'_frozen',False) or self.stop.is_set() or p.poll() is not None: alive[0]=now;continue
                    if now-alive[0]>limit:
                        stall.set()
                        try:
                            with log.open('a',encoding='utf-8') as note:note.write(f'\nSTALL {limit:.0f}초 동안 FFmpeg 진행 출력이 없어 자동 중단합니다.\n')
                        except OSError:pass
                        self.terminate(p);return
            threading.Thread(target=watchdog,daemon=True).start()
            try:
                for line in p.stdout:
                    alive[0]=time.monotonic()
                    if self.stop.is_set(): break
                    k,_,v = line.strip().partition('=')
                    values[k] = v
                    if k=='out_time_us' and total and re.fullmatch(r'-?\d+', v):
                        with self.lock:
                            fraction=max(0,min(1,float(v)/1e6/total))
                            self.progress['percent']=min(99.9,fraction*100)
                            elapsed=time.monotonic()-process_started
                            if fraction>.005 and elapsed>1:self.progress['remaining_seconds']=elapsed/fraction*(1-fraction)
                            if time.monotonic()-checkpoint>=5:self.save();checkpoint=time.monotonic()
                    if k=='speed':
                        self.progress['speed'] = v
                        current = next((j for j in self.jobs if j['id']==self.progress.get('id')), None)
                        if current and shutil.disk_usage(pathfit.fit_existing(Path(current['output']).parent)).free < 256*1024**2: raise ValueError('여유 공간이 256 MiB 미만이므로 중단합니다.')
                if self.stop.is_set():
                    self.terminate(p); raise Stopped()
                if stall.is_set():raise RuntimeError(f'FFmpeg 정체: {limit/60:g}분 넘게 진행이 없어 자동 중단했습니다. 로그: '+str(log))
                if p.wait(): raise RuntimeError('FFmpeg 실패. 로그: '+str(log))
                return values
            finally:
                done.set()
                if p.poll() is None: self.terminate(p)
                p.stdout.close(); self.proc = None

    @staticmethod
    def stall_seconds():
        # Default 10 minutes; LECTURE_SAFE_STALL_SECONDS overrides it (0 turns the watchdog off).
        try:value=float(os.environ.get('LECTURE_SAFE_STALL_SECONDS','600'))
        except ValueError:value=600.0
        return value if value>0 else 1e12

    @staticmethod
    def terminate(p):
        if p.poll() is not None: return
        from suspend import resume_process
        resume_process(p.pid)  # a frozen process cannot handle SIGTERM until continued
        p.terminate()
        try: p.wait(timeout=5)
        except subprocess.TimeoutExpired: p.kill(); p.wait()

    @staticmethod
    def is_portrait(info):
        """True for phone clips shot upright: displayed height greater than width (rotation flag taken into account)."""
        for stream in (info or {}).get('streams', []):
            if stream.get('codec_type') != 'video' or not stream.get('width') or not stream.get('height'):
                continue
            w, h = stream['width'], stream['height']
            for d in stream.get('side_data_list') or []:
                try:
                    if 'rotation' in d and abs(int(float(d['rotation']))) % 180 == 90:
                        w, h = h, w
                except (TypeError, ValueError):
                    pass
            return h > w
        return False

    @staticmethod
    def expected_dims(stream):
        """Phone clips store 1920x1080 plus a -90/90 rotation flag; re-encoding applies it, so the result may be 1080x1920."""
        w,h=stream.get('width'),stream.get('height')
        dims={(w,h)}
        for d in stream.get('side_data_list') or []:
            try:
                if 'rotation' in d and abs(int(float(d['rotation'])))%180==90:dims.add((h,w))
            except (TypeError,ValueError):pass
        return dims

    def validate(self,j,path,log):
        info = self.probe(path); src = j.get('expected') or j['sources'][0]
        if abs(info['duration']-j['duration'])>max(1.0,len(j['sources'])*0.25): raise ValueError('전체 길이 검증 실패')
        if len(info['streams']) != len(src['streams']): raise ValueError('스트림 개수 검증 실패')
        for a,b in zip(src['streams'],info['streams']):
            if a['codec_type']!=b['codec_type']: raise ValueError('스트림 순서/유형 검증 실패')
            if a['codec_type']=='video':
                if b['codec_name']!=(a['codec_name'] if j.get('smart',{}).get('action') in ('copy','hybrid') else codec_spec(j['encoder'])['codec']) or (b['width'],b['height']) not in self.expected_dims(a): raise ValueError('선택 코덱/해상도 검증 실패')
            elif a['codec_type']=='audio' and (a.get('channels'),a.get('sample_rate')) != (b.get('channels'),b.get('sample_rate')): raise ValueError('오디오 채널/샘플레이트 검증 실패')
            elif ('aac' if j['sample'] and a['codec_type']=='audio' and codec_spec(j['encoder'])['codec']!='prores' else a['codec_name'])!=b['codec_name']: raise ValueError('보존 스트림 코덱 검증 실패')
        decoded = self.run_process([self.ffmpeg,'-hide_banner','-nostdin','-v','error','-xerror','-err_detect','explode','-i',str(path),'-map','0:v','-map','0:a?','-progress','pipe:1','-nostats','-f','null','-'],log,j['duration'])
        end = decoded.get('out_time_us','N/A')
        if not re.fullmatch(r'-?\d+',end) or float(end)/1e6 < j['duration']-max(1.0,len(j['sources'])*0.25): raise ValueError('디코딩된 실제 끝 시각이 전체 길이보다 짧습니다.')
        return info

    def compare(self,j,part,log):
        offset = min(1.0,j['duration']/2)
        for label, source, seek in [('source',j['sources'][0]['path'],j['sample'][0]+offset),('result',str(part),offset)]:
            png=self.root/(j['id']+'-'+label+'.png')
            if png.exists(): png.unlink()
            self.run_process([self.ffmpeg,'-hide_banner','-nostdin','-n','-v','error','-ss',str(seek),'-i',source,'-map','0:v:0','-frames:v','1',str(png)],log)
        self.run_process([self.ffmpeg,'-hide_banner','-nostdin','-v','info','-ss',str(j['sample'][0]),'-i',j['sources'][0]['path'],'-i',str(part),'-filter_complex','[0:v:0]setpts=PTS-STARTPTS'+(',scale=%d:%d:flags=lanczos'%tuple(j['scale_to']) if j.get('scale_to') else '')+'[a];[1:v:0]setpts=PTS-STARTPTS[b];[a][b]ssim=shortest=1','-t',str(j['duration']),'-an','-f','null','-'],log)
        found=re.findall(r'All:([0-9.]+)',log.read_text(encoding='utf-8'))
        j['ssim']=float(found[-1]) if found else None
        j['projected_bytes']=int(part.stat().st_size/j['duration']*j['sources'][0]['duration'])

    def _work(self, job_ids=None):
        for j in self.jobs[:]:
            if job_ids is not None and j["id"] not in job_ids: continue
            if self.stop.is_set(): break
            if j['status'] not in ('pending','interrupted'): continue
            part = Path(j['output']+'.partial'); log = self.root/(j['id']+'.log')
            with self.lock:
                if j['status'] not in ('pending','interrupted'):continue
                context=getattr(self._local,'context',None)
                if context:
                    original=j;j=copy.deepcopy(original);context.job=j;original['status']='encoding'
                j['status']='encoding'
                j['execution_parallelism']='mixed' if context and context.mixed else self.max_parallel
                j['execution_environment_id']=self.environment['id']
                j['estimate_at_start']=time_estimate(j,self.time_history)
                if j['estimate_at_start']['known']:j['estimated_at_start_seconds']=j['estimate_at_start']['total_seconds']
                j.update(started_at=time.time(),finished_at=None,attempts=j.get('attempts',0)+1)
                entry={'job_id':j['id'],'started_at':j['started_at'],'status':'encoding','elapsed_seconds':0}
                self.time_history.append(entry)
                self._clock={'job':j,'entry':entry,'start':time.monotonic(),'base':j.get('elapsed_seconds',0),'phase':'encoding','phase_start':time.monotonic()}
                for key in ('encode_seconds','analysis_seconds','validation_seconds','compare_seconds'):j.pop(key,None)
            try:
                pathfit.clear_cache()
                for r in j['sources']:r['path']=str(pathfit.fit_existing(r['path']))
                for r in j['sources']:
                    if fingerprint(r['path']) != {k:r[k] for k in ('size','mtime_ns')}: raise ValueError('분석 이후 원본이 변경되었습니다. 다시 분석하세요.')
                pathfit.make_dirs(Path(j['output']).parent)  # output folder may have been removed after queueing; recreate only the empty folder
                if Path(pathfit.fit_existing(j['output'])).exists(): raise ValueError('출력 파일이 이미 존재합니다. 덮어쓰지 않습니다.')
                if Path(pathfit.fit_existing(part)).exists(): Path(pathfit.fit_existing(part)).unlink() # only this app-owned partial, never sources
                self.check_space(j)
                j.pop('error',None)
                j['status']='encoding'; self._phase('encoding'); self.progress={'id':j['id'],'percent':0}; self.save()
                started = time.monotonic()
                analysis_started=time.monotonic()
                try:smart.prepare(self,j,log)
                finally:j['analysis_seconds']=time.monotonic()-analysis_started
                self.save()
                if j.get('smart',{}).get('action')=='hybrid':smart.execute_hybrid(self,j,part,log)
                elif j.get('normalization'): self.normalized_merge(j,part,log)
                else: self.run_process(self.command(j,part),log,j['duration'])
                # SMB shares may store the name in another Unicode form than the one passed to ffmpeg; re-resolve it from the listing.
                pathfit.clear_cache();part=pathfit.fit_existing(part)
                smart.guard_result(self,j,part,log)
                j['encode_seconds'] = time.monotonic()-started
                j['status']='validating'; self._phase('validating'); self.save()
                started = time.monotonic(); result = self.validate(j,part,log)
                j['validation_seconds'] = time.monotonic()-started
                if j['sample']:
                    self._phase('comparing');comparison_started=time.monotonic()
                    try: self.compare(j,part,log)
                    except Stopped: raise
                    except Exception as e: j['comparison_error']=str(e)
                    finally:j['compare_seconds']=time.monotonic()-comparison_started
                for r in j['sources']:
                    if fingerprint(r['path']) != {k:r[k] for k in ('size','mtime_ns')}: raise ValueError('처리 중 원본 변경 감지')
                warnings=publish(part,j['output'],cancelled=self.stop.is_set)
                if warnings:j.setdefault('cleanup_warnings',[]).extend(warnings)
                j.update(result_codec=next(s['codec_name'] for s in result['streams'] if s['codec_type']=='video'),status='done',result_bytes=result['size'],result_duration=result['duration'],speed=j['duration']/j['encode_seconds'],verified='duration+streams+full_decode')
            except Exception as e:
                j['status']='interrupted' if self.stop.is_set() or isinstance(e,Stopped) else 'needs_review' if isinstance(e,smart.ReviewRequired) else 'failed'
                j['error']=str(e)
                with log.open('a',encoding='utf-8') as f: f.write('\n'+repr(e)+'\n')
            finally:
                with self.lock:
                    self._update_clock()
                    j['finished_at']=time.time()
                    entry.update(status=j['status'],finished_at=j['finished_at'])
                    if j['status']=='done':entry.update(profile=timing_profile(j),duration=j['duration'],sample=j.get('sample'),**{k:j[k] for k in ('encode_seconds','analysis_seconds','validation_seconds','compare_seconds') if k in j})
                    self._clock=None
                    self.save(); self.report()
        self.progress={}

    def retry(self,jid):
        with self.lock:
            if self.worker and self.worker.is_alive(): raise ValueError('먼저 대기열을 중지하세요.')
            j = next(j for j in self.jobs if j['id']==jid)
            if j['status'] not in ('failed','interrupted'): raise ValueError('실패/중단 작업만 재시도 가능')
            j['status']='pending'; self.save()
            if self.queue_automatic:self._ensure_dispatch()

    def remove(self, jid=None, pending_only=False):
        """Forget queue entries only; never unlink media, partials, frames or logs."""
        with self.lock:
            if self.worker and self.worker.is_alive():
                raise ValueError('먼저 중지를 누르고 현재 작업이 멈출 때까지 기다리세요.')
            if pending_only:
                removed = [j for j in self.jobs if j['status']=='pending']
            else:
                removed = [j for j in self.jobs if j['id']==jid]
                if not removed: raise ValueError('대기열에서 작업을 찾을 수 없습니다.')
            ids = {j['id'] for j in removed}
            self.jobs = [j for j in self.jobs if j['id'] not in ids]
            self.save(); self.report()
            return {'removed':len(removed)}

    def clear_completed(self):
        """Forget only finished queue rows; keep media and deduplication history."""
        with self.lock:
            removed=[j for j in self.jobs if j['status']=='done']
            self.completed.capture(self.jobs)
            self.jobs=[j for j in self.jobs if j['status']!='done']
            self.save();self.report()
            return {'removed':len(removed)}

    def report(self):
        with self.lock:
            path = self.root/'results.csv'; tmp=self.root/'results.csv.tmp'
            keys = ['id','status','output','encoder','audio_mode','duration','estimated_total_seconds','estimated_at_start_seconds','started_at','finished_at','attempts','elapsed_seconds','encode_seconds','analysis_seconds','validation_seconds','compare_seconds','speed','result_bytes','result_duration','verified','strategy','smart_quality','result_codec','error']
            with tmp.open('w',newline='',encoding='utf-8-sig') as f:
                w=csv.DictWriter(f,fieldnames=keys,extrasaction='ignore'); w.writeheader()
                for j in self.jobs: w.writerow(j)
            os.replace(tmp,path)
            return path

    def snapshot(self):
        with self.lock:
            self._update_clock()
            estimates=[];legacy_refs={};pending_totals={}
            for j in self.jobs:
                key=(j['encoder'],j['bitrate'],j['crf'],j.get('audio_mode','preserve'))
                if j['status'] in ('pending','interrupted') and not j.get('user_paused'):pending_totals[key]=pending_totals.get(key,0)+j['duration']
                if j.get('strategy','manual')=='manual' and j['status']=='done' and j.get('execution_environment_id',j.get('environment_id'))==self.environment['id'] and j.get('speed',0)>0 and j.get('duration',0)>0 and 'validation_seconds' in j:legacy_refs[key]=j
            for key,j in legacy_refs.items():
                pending=pending_totals.get(key,0)
                estimates.append({'reference':j['id'],'encoder':j['encoder'],'speed':j['speed'],'validation_hours_per_media_hour':j['validation_seconds']/j['duration'],'remaining_encode_hours':pending/j['speed']/3600,'remaining_validation_hours':pending*j['validation_seconds']/j['duration']/3600,'note':'동일 설정 기준, 내용·해상도·발열·디스크에 따라 달라짐'})
            index=history_index(self.time_history)
            jobs=json.loads(json.dumps([{**j,'smart':smart.public(j['smart'])} if j.get('smart') else j for j in self.jobs]))
            wait=0;wait_known=True
            for j in jobs:
                t=j['timing']=self.job_timing(j,index)
                if j['status'] in ('pending','interrupted','encoding','validating') and not j.get('user_paused') and (not self.queue_automatic or j['status']!='interrupted'):
                    if wait_known:t['wait_seconds']=wait
                    if 'remaining_seconds' in t:
                        wait+=t['remaining_seconds']
                        if wait_known:t['queue_finish_seconds']=wait
                    else:wait_known=False
            if self.max_parallel>1:
                for job in jobs:
                    job['timing'].pop('wait_seconds',None);job['timing'].pop('queue_finish_seconds',None)
            remaining=[({'known':True,'total_seconds':j['timing']['remaining_seconds']} if 'remaining_seconds' in j['timing'] else {'known':False}) for j in jobs if j['status'] in ('pending','interrupted','encoding','validating') and not j.get('user_paused') and (not self.queue_automatic or j['status']!='interrupted')]
            summary=dict(sum_estimates(remaining),completed=sum(j['status']=='done' for j in jobs),completed_seconds=sum(j.get('elapsed_seconds',0) for j in jobs if j['status']=='done'),queue_elapsed_seconds=sum(j.get('elapsed_seconds',0) for j in jobs),history_seconds=sum(r.get('elapsed_seconds',0) for r in self.time_history),history_attempts=len(self.time_history),history_approximate=any(r.get('approximate') for r in self.time_history))
            summary['parallel']=self.max_parallel
            if self.max_parallel>1 and remaining:
                plan=parallel_schedule(jobs,self.max_parallel,resume_interrupted=not self.queue_automatic)
                summary['known']=plan['known']
                if plan['known']:
                    summary['wall_remaining_seconds']=plan['seconds']
                    for job in jobs:job['timing'].update(plan['jobs'].get(job['id'],{}))
                    summary['parallel_note']='동시 설정의 실측과 현재 진행률 기반 추정 · CPU/GPU/디스크 경합에 따라 달라집니다.'
                else:summary['parallel_note']='동시 설정의 측정 자료가 부족해 전체 완료 시각은 미정입니다. 작업별 실측을 확인하세요.'
            return json.loads(json.dumps({'platform':sys.platform,'encoder_profiles':self.encoder_profiles(),'encoder_checks':self.encoder_checks,'nvidia_check':self.nvidia_check,'environment':self.environment,'tail_checks':self.tail_checks,'tail_batch':self.tail_batch,'catalog':self.catalog,'candidates':self.candidates,'jobs':jobs,'timing_summary':summary,'queue_control':self.queue_status(),'active_progress':{k:dict(v.progress) for k,v in self._active.items()},'progress':self.progress,'message':self.message,'estimates':estimates,'running':bool(self.worker and self.worker.is_alive())}))
