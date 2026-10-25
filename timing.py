"""Measured estimates only: no invented hardware speeds or off-line elapsed time."""
import json, math
from codec_presets import spec as codec_spec

def profile(job):
    videos=sorted({(s.get('codec_name'),s.get('width'),s.get('height'),s.get('avg_frame_rate') or s.get('r_frame_rate')) for r in job['sources'] for s in r['streams'] if s['codec_type']=='video'})
    result={'concurrency':job.get('execution_parallelism',1),'environment':job.get('execution_environment_id',job.get('environment_id')),'gpu':job.get('gpu_index') if job['encoder'].endswith('_nvenc') else None,'storage':job.get('storage_id'),'input_storage':sorted({r['source_device'] for r in job['sources'] if r.get('source_device') is not None}),'encoder':job['encoder'],'quality':job.get('crf',26) if codec_spec(job['encoder'])['kind']=='crf' else job.get('bitrate',2500),'preset':job.get('preset',codec_spec(job['encoder'])['preset']),'prores_profile':job.get('prores_profile',2) if codec_spec(job['encoder'])['codec']=='prores' else None,'audio_mode':job.get('audio_mode','preserve'),'normalized':bool(job.get('normalization')),'videos':json.loads(json.dumps(videos))}

    if job.get("strategy","manual")!="manual":result["smart"]={"strategy":job["strategy"],"tier":job.get("smart_quality"),"action":job.get("smart",{}).get("action"),"rate":job.get("smart_rate")}
    return result

def history_index(history):
    groups={}
    for r in history:
        if r.get('profile',{}).get('concurrency')=='mixed':continue
        if r.get('status')=='done' and r.get('profile') and r.get('duration',0)>0 and r.get('encode_seconds',0)>0 and r.get('validation_seconds',-1)>=0:
            if not all(math.isfinite(r[k]) for k in ('duration','encode_seconds','validation_seconds')):continue
            if r['profile'].get('smart') and (not isinstance(r.get('analysis_seconds'),(int,float)) or not math.isfinite(r['analysis_seconds']) or not 0<=r['analysis_seconds']<=r['encode_seconds']):continue
            key=json.dumps(r['profile'],sort_keys=True)
            groups.setdefault(key,[]).append(r)
    return {key:rows[-8:] for key,rows in groups.items()}

def estimate(job, history):
    if job.get('smart',{}).get('action')=='hybrid':return {'known':False,'reason':'혼합 병합은 복사·압축 비율이 달라 실제 경과 시간을 표시합니다.'}
    key=profile(job)
    index=history if isinstance(history,dict) else history_index(history)
    refs=index.get(json.dumps(key,sort_keys=True),[])
    if not refs:return {'known':False,'reason':'같은 PC·GPU·출력 디스크·인코더·화질·사운드·영상 형식의 미리보기 또는 완료 작업이 필요합니다.'}
    duration=sum(r['duration'] for r in refs)
    encode=job['duration']*sum(max(0,r['encode_seconds']-(r.get('analysis_seconds',0) if r['profile'].get('smart') else 0)) for r in refs)/duration
    validate=job['duration']*sum(r['validation_seconds'] for r in refs)/duration
    compare=0;samples=[]
    if job.get('sample'):
        samples=[r for r in refs if r.get('sample') and r.get('compare_seconds',-1)>=0]
        if samples:compare=job['duration']*sum(r['compare_seconds'] for r in samples)/sum(r['duration'] for r in samples)
    analysis=job.get('analysis_seconds',0) if key.get('smart') else 0
    return {'known':True,'analysis_seconds':analysis,'encode_seconds':encode+analysis,'validation_seconds':validate,'compare_seconds':compare,'total_seconds':analysis+encode+validate+compare,'references':len(refs),'sample_based':all(r.get('sample') for r in refs),'comparison_unmeasured':bool(job.get('sample') and not samples),'note':'실측 기반 추정 · 영상 내용, 디스크, 발열에 따라 달라집니다.'}

def sum_estimates(values):
    known=[v for v in values if v.get('known')]
    return {'known':len(known)==len(values),'known_seconds':sum(v['total_seconds'] for v in known),'unknown_count':len(values)-len(known),'count':len(values)}
