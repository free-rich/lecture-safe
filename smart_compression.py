"""Conservative, measured compression: preserve compact sources, calibrate others, never promise OCR."""
import time
import copy
import hashlib
import json
import math
import re
import shutil
from fractions import Fraction
from pathlib import Path
from scratch import workspace

VERSION = 5
TIERS = {'text': {'ssim': .985, 'edge': .96}, 'balanced': {'ssim': .975, 'edge': .94}}
SUPPORTED = ('hevc_videotoolbox', 'hevc_nvenc', 'hevc_qsv', 'libx265')

class ReviewRequired(ValueError): pass


def source_budget(job):
    return sum(r['size'] * ((r.get('trim_end', r['duration'])-r.get('trim_start', 0))/r['duration']) for r in job['sources'])


def compact(row):
    v = next(s for s in row['streams'] if s['codec_type']=='video')
    if v['codec_name'] not in ('h264', 'hevc', 'av1', 'vp9'): return False
    fps = float(Fraction(v.get('avg_frame_rate') or v['r_frame_rate']))
    # Conservative shortcut only; bitrate alone never proves visual quality.
    threshold = max(350, min(1600, 900*v['width']*v['height']/(1920*1080)*fps/30))
    return row['size']*8/row['duration']/1000 <= threshold


def windows(row, preview=None):
    start = row.get('trim_start', 0);end = row.get('trim_end',row['duration'])
    if preview: start, end = preview[0], preview[0]+preview[1]
    length = min(6., end-start)
    if length < .5: raise ReviewRequired('자동 화질 검사에는 0.5초 이상이 필요합니다.')
    span = end-start-length
    v=next(s for s in row['streams'] if s['codec_type']=='video')
    fps=float(Fraction(v.get('avg_frame_rate') or v['r_frame_rate']))
    length=max(1,math.floor(length*fps))/fps
    return [(min(end-length,max(start,math.ceil((start+span*f)*fps-1e-7)/fps)),length) for f in ((.1,.5,.9) if span>1 else (0.,))]


def rates(encoder, tier):
    values = ([75,85,95] if tier=='text' else [65,75,85]) if encoder.endswith('_videotoolbox') else ([26,22,18] if tier=='text' else [29,26,23])
    return [{'mode': 'quality' if encoder.endswith('_videotoolbox') else 'crf' if encoder=='libx265' else 'cq' if encoder.endswith('_nvenc') else 'icq', 'value':q} for q in values]


def options(job):
    r=job['smart_rate'];q=str(r['value']);encoder=job['encoder']
    if encoder.endswith('_videotoolbox'):return ['-q:v',q]
    if encoder.endswith('_nvenc'):return ['-rc','vbr','-cq',q,'-b:v','0']
    if encoder.endswith('_qsv'):return ['-global_quality',q,'-b:v','0']
    if encoder=='libx264':return ['-crf',q,'-preset',job.get('preset') or 'medium','-threads','4']
    if encoder=='libx265':return ['-crf',q,'-preset',job.get('preset') or 'medium','-x265-params','log-level=error:pools=4']
    raise ReviewRequired('자동 압축을 지원하는 HEVC 인코더를 선택하세요.')


def can_copy(engine, job):
    rows=job['sources']
    # Only a prefix can be copied safely without seeking to a non-keyframe.
    # Full decoding and duration validation still gate final publication.
    edits=any('trim_start' in r for r in rows)
    prefixes=all(r.get('trim_start',0)==0 and (job.get('strategy')=='copy' or compact(r)) for r in rows)
    return (not job.get('sample') and job.get('audio_mode','preserve')=='preserve' and (not edits or prefixes) and all(engine.signature(r)==engine.signature(rows[0]) for r in rows))


def preserve(engine, job, reason):
    if not can_copy(engine,job):raise ReviewRequired(reason+' · 원본 스트림을 유지할 수 없는 구성입니다. 개별 처리 또는 수동 설정을 검토하세요.')
    job['normalization']=None;job['expected']=None;job.pop('smart_rate',None)
    job['smart'].update(action='copy',reason=reason,projected_bytes=int(source_budget(job)))


def summary(job):
    rows=job['sources'];small=[compact(r) for r in rows]
    return {'compact_count':sum(small),'count':len(rows),'source_bytes':int(source_budget(job)),'classification':'compact' if all(small) else 'mixed' if any(small) else 'large'}


def cache_key(engine,job):
    value={'version':VERSION,'environment':engine.environment['id'],'encoder':job['encoder'],'gpu':job.get('gpu_index'),'tier':job['smart_quality'],'audio':job['audio_mode'],'normalization':job.get('normalization'),'preset':job.get('preset'),'sample':job.get('sample'),'sources':[{k:r.get(k) for k in ('path','size','mtime_ns','trim_start','trim_end')} for r in job['sources']]}
    return hashlib.sha256(json.dumps(value,sort_keys=True).encode()).hexdigest()



def audio_bps(job,row):
    total=0
    for stream in row['streams']:
        if stream['codec_type']!='audio':continue
        if job.get('normalization'):channels=job['normalization']['channels'];rate=96000 if channels==1 else 192000
        elif job.get('audio_mode') in ('mono','stereo'):rate=96000 if job['audio_mode']=='mono' else 192000
        else:
            try:rate=float(stream.get('bit_rate') or stream.get('tags',{}).get('BPS') or (128000 if stream.get('channels')==1 else 256000))
            except (ValueError,TypeError):rate=256000
        total+=rate
    return total


def metrics(engine, source, encoded, start, length, log):
    # Full-resolution comparisons; edge image similarity is a proxy, not text recognition.
    filters='[0:v:0]setpts=PTS-STARTPTS,format=yuv420p,split[a][ae];[1:v:0]setpts=PTS-STARTPTS,format=yuv420p,split[b][be];[a][b]ssim@pixel=shortest=1[p];[ae]format=gray,edgedetect[aa];[be]format=gray,edgedetect[bb];[aa][bb]ssim@edge=shortest=1[e]'
    engine.run_process([engine.ffmpeg,'-hide_banner','-nostdin','-v','info','-ss',str(start),'-i',source,'-i',str(encoded),'-filter_complex',filters,'-map','[p]','-map','[e]','-t',str(length),'-an','-f','null','-'],log,length)
    text=log.read_text(encoding='utf-8')
    values={}
    for label in ('pixel','edge'):
        found=re.findall(r'ssim@'+label+r'[^\n]*All:([0-9.]+)',text)
        if not found:raise ReviewRequired('자동 화질 점수를 계산하지 못했습니다.')
        value=float(found[-1])
        if not math.isfinite(value):raise ReviewRequired('유효한 화질 점수가 없습니다.')
        values[label]=value
    return values


def prepare(engine, job, log):
    if job.get('strategy','manual')=='manual':return
    job['smart']={'version':VERSION,'action':'analyzing',**summary(job)}
    if job['strategy']=='copy':
        preserve(engine,job,'재인코딩 없이 영상·오디오 스트림 유지');return
    if job['encoder'] not in SUPPORTED and not job.get('_hybrid_part'):raise ReviewRequired('자동 용량 축소는 Apple HEVC / NVIDIA HEVC / Intel HEVC / x265를 지원합니다. 다른 코덱은 수동 모드를 사용하세요.')
    if job.get('normalization') and any(Fraction(next(s for s in r['streams'] if s['codec_type']=='video').get('avg_frame_rate') or next(s for s in r['streams'] if s['codec_type']=='video')['r_frame_rate'])!=Fraction(job['normalization']['fps']) for r in job['sources']):raise ReviewRequired('프레임률을 바꾸는 병합은 자동 화질 검사 범위를 벗어납니다. 수동 설정을 검토하세요.')
    if not job.get('sample'):
        c=job['smart']['classification']
        if c=='compact' and can_copy(engine,job):preserve(engine,job,'이미 작은 파일: 재인코딩 없이 원본 품질·비트레이트 유지');return
        if c=='mixed':
            if can_copy(engine,job) and all(next(s for s in r['streams'] if s['codec_type']=='video')['codec_name']=='h264' for r in job['sources']):
                job['normalization']=None;job['expected']=None
                job['smart'].update(action='hybrid',reason='호환되는 H.264 혼합 병합: 작은 파일은 원본 스트림 유지, 큰 파일만 같은 H.264 계열로 자동 압축')
                return
            # Explicit normalization/edits allow measured whole-group calibration.
            if not job.get('normalization'):raise ReviewRequired('작은 파일과 큰 파일이 섞인 병합입니다. 형식을 맞춰 병합을 승인하거나 개별 처리하세요.')
    cache=engine.smart_cache;key=cache_key(engine,job)
    with engine.lock:cached=copy.deepcopy(cache.get(key))
    if cached is not None:
        result=cached;job['smart'].update(result,cached=True)
        if result['action']=='encode':job['smart_rate']=result['rate']
        else:preserve(engine,job,result['reason'])
        return
    if any(s.get('pix_fmt') not in (None,'yuv420p','yuvj420p','nv12') for r in job['sources'] for s in r['streams'] if s['codec_type']=='video'):raise ReviewRequired('자동 압축은 SDR 8-bit 4:2:0 입력만 처리합니다. 10-bit/4:2:2/4:4:4 입력은 원본 보존 또는 수동 설정을 검토하세요.')
    trials=[];threshold=TIERS[job['smart_quality']]
    with workspace(job,log) as directory:
        candidates=rates(job['encoder'],job['smart_quality'])
        for rate in candidates:
            tests=[];estimated=0
            for i,row in enumerate(job['sources']):
                samples=windows(row,job.get('sample'))
                sample_bytes=0;sample_seconds=0
                for k,(start,length) in enumerate(samples):
                    engine.progress.update(stage=f'자동 샘플 검사 · 화질 {rate["value"]} · 파일 {i+1}/{len(job["sources"])} · 구간 {k+1}/{len(samples)}',percent=0)
                    if shutil.disk_usage(directory).free<256*1024**2:raise ReviewRequired('자동 샘플 검사 공간이 부족합니다.')
                    clip=directory/f'{rate["value"]}-{i}-{k}.mkv'
                    clip.unlink(missing_ok=True)
                    sub=dict(job,sources=[row],sample=[start,length],duration=length,smart_rate=rate,smart_trial=True,normalization=None,expected=None)
                    engine.run_process(engine.command(sub,clip),log,length)
                    if abs(engine.probe(clip)['duration']-length)>1:raise ReviewRequired('샘플 길이 검증 실패')
                    score=metrics(engine,row['path'],clip,start,length,directory/f'{rate["value"]}-{i}-{k}.log')
                    tests.append(dict(path=row['path'],start=start,length=length,bytes=clip.stat().st_size,**score))
                    sample_bytes+=clip.stat().st_size;sample_seconds+=length
                    clip.unlink()
                kept=job['duration'] if job.get('sample') else row.get('trim_end',row['duration'])-row.get('trim_start',0)
                estimated+=(sample_bytes/sample_seconds+audio_bps(job,row)/8)*kept
            trial={'rate':rate,'min_ssim':min(t['pixel'] for t in tests),'min_edge':min(t['edge'] for t in tests),'projected_bytes':int(estimated),'samples':tests}
            trial['passed']=trial['min_ssim']>=threshold['ssim'] and trial['min_edge']>=threshold['edge']
            trials.append(trial)
            # Detailed lecture screens may narrowly miss edge quality even at CRF 23.
            # Try better quality, never a weaker threshold, and retain the savings guard.
            if len(trials)==3 and job['encoder']=='libx265' and job['smart_quality']=='balanced' and not any(t['passed'] for t in trials):
                candidates.extend({'mode':'crf','value':q} for q in (20,17))
        qualified=[t for t in trials if t['passed'] and (job.get('sample') or t['projected_bytes']<=source_budget(job)*.9)]
        result={'trials':trials,'threshold':threshold,'cache_key':key}
        if qualified:
            best=min(qualified,key=lambda t:t['projected_bytes'])
            result.update(action='encode',rate=best['rate'],projected_bytes=best['projected_bytes'],reason='여러 구간의 화면·윤곽 유사도 기준 통과 + 예상 10% 이상 절감' if not job.get('sample') else '미리보기 구간 화질 기준 통과 · 전체 작업은 별도 자동 판단')
            job['smart_rate']=best['rate']
        elif job.get('sample'):
            raise ReviewRequired('미리보기 구간의 화질 기준을 충족하지 못했습니다. 원본을 유지하거나 수동 모드에서 비교하세요.')
        else:
            result.update(action='copy',reason='화질 기준과 절감률을 동시에 충족하지 못해 원본 스트림 유지')
            job['smart'].update(result)
            try:preserve(engine,job,result['reason'])
            except ReviewRequired:
                job['smart'].update(action='review',reason='모든 자동 후보가 화질 또는 10% 절감 기준 미달이며 편집/병합 구성상 원본 복사도 불가합니다.')
                raise
        job['smart'].update(result)
        with engine.lock:
            cache[key]=copy.deepcopy(result);engine.save_smart_cache()


def guard_result(engine,job,part,log):
    if job.get('strategy','manual')=='manual' or job.get('sample'):return
    if job['smart']['action']=='hybrid' and part.stat().st_size>max(source_budget(job)*1.02,source_budget(job)+1024**2):
        preserve(engine,job,'혼합 병합 결과의 용량 증가 감지: 원본 스트림 유지로 전환')
        part.unlink();engine.run_process(engine.command(job,part),log,job['duration'])
    if job['smart']['action']=='encode' and part.stat().st_size>source_budget(job)*.9:
        part.unlink()
        preserve(engine,job,'실제 결과의 절감률이 10% 미만: 결과를 채택하지 않고 원본 스트림 유지')
        engine.run_process(engine.command(job,part),log,job['duration'])
        if job['smart'].get('cache_key') and job['smart']['cache_key'] in engine.smart_cache:
            with engine.lock:
                engine.smart_cache[job['smart']['cache_key']].update(action='copy',reason=job['smart']['reason'],projected_bytes=int(source_budget(job)))
                engine.save_smart_cache()
    copy_budget=sum(r['size'] for r in job['sources']) if any('trim_start' in r for r in job['sources']) else source_budget(job)
    if job['smart']['action']=='copy' and part.stat().st_size>max(copy_budget*1.02,copy_budget+1024**2):
        part.unlink()
        raise ReviewRequired('스트림 복사 결과의 용량 증가가 허용 범위를 넘었습니다. 원본을 유지하고 결과 채택을 보류합니다.')


def execute_hybrid(engine, job, part, log):
    """Keep compact H.264 packets, encode only large siblings with the same codec family."""
    encoder={'hevc_videotoolbox':'h264_videotoolbox','hevc_nvenc':'h264_nvenc','hevc_qsv':'h264_qsv','libx265':'libx264'}[job['encoder']]
    encoded=[];reports=[]
    with workspace(job,log) as directory:
        for i,row in enumerate(job['sources']):
            engine.progress.update(stage=f'혼합 병합: 파일 {i+1}/{len(job["sources"])}',percent=0)
            if compact(row):
                encoded.append(row);reports.append(dict(path=row['path'],action='copy',source_bytes=row['size'],result_bytes=row['size'],reason='이미 작은 파일 · 원본 스트림 유지'));continue
            clip=directory/(str(i)+'.mkv')
            sub=dict(job,id=job['id']+'h'+str(i),encoder=encoder,sources=[row],sample=None,duration=row['duration'],output=str(clip),normalization=None,expected=None,_hybrid_part=True)
            sub.pop('smart',None);sub.pop('smart_rate',None)
            analysis_started=time.monotonic()
            try:prepare(engine,sub,log)
            finally:job['analysis_seconds']=job.get('analysis_seconds',0)+time.monotonic()-analysis_started
            if sub['smart']['action']=='copy':
                encoded.append(row);reports.append(dict(path=row['path'],action='copy',source_bytes=row['size'],result_bytes=row['size'],reason=sub['smart']['reason'],trials=sub['smart'].get('trials',[])));continue
            engine.run_process(engine.command(sub,clip),log,row['duration']);guard_result(engine,sub,clip,log)
            if sub['smart']['action']=='copy':encoded.append(row)
            else:encoded.append(engine.probe(clip))
            reports.append(dict(path=row['path'],action=sub['smart']['action'],encoder=encoder,rate=sub.get('smart_rate'),source_bytes=row['size'],result_bytes=clip.stat().st_size,trials=sub['smart'].get('trials',[])))
        job['smart'].update(parts=reports,projected_bytes=sum(r['result_bytes'] for r in reports))
        if all(r['action']=='copy' for r in reports):job['smart'].update(action='copy',reason='큰 부분도 화질·절감 기준을 동시에 충족하지 못해 모든 원본 스트림 유지')
        merge=dict(job,sources=encoded)
        engine.run_process([engine.ffmpeg,'-hide_banner','-nostdin','-n','-v','warning',*engine.input_args(merge),'-map','0','-c','copy','-progress','pipe:1','-nostats','-f','matroska',str(part)],log,job['duration'])


def public(info):
    """Keep frequent dashboard polls small; detailed sample windows remain in local queue/cache."""
    def trial(t):return {**{k:v for k,v in t.items() if k!='samples'},'sample_count':len(t.get('samples',[]))}
    result={k:v for k,v in info.items() if k not in ('trials','parts')}
    if 'trials' in info:result['trials']=[trial(t) for t in info['trials']]
    if 'parts' in info:result['parts']=[{**{k:v for k,v in p.items() if k!='trials'},'trials':[trial(t) for t in p.get('trials',[])]} for p in info['parts']]
    return result
