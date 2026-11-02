"""Explicit keep ranges and non-destructive tail candidates."""
import math, re, subprocess, threading
from pathlib import Path
import pathfit

def apply_ranges(rows,cuts=None,require_approval=True):
    cuts=cuts or {}
    valid={r['path'] for r in rows}
    if set(cuts)-valid:raise ValueError('선택하지 않은 파일의 구간 설정입니다.')
    result=[]
    for original in rows:
        r=dict(original);c=cuts.get(r['path'])
        if c:
            start,end=float(c.get('start',0)),float(c.get('end',r['duration']))
            if not all(map(math.isfinite,(start,end))) or not 0<=start<end<=r['duration'] or end-start<1:raise ValueError('유지할 구간은 원본 안의 1초 이상이어야 합니다.')
            if require_approval and (start>0 or end<r['duration']-.001) and c.get('approved') is not True:raise ValueError('각 파일의 유지 구간을 확인하고 승인하세요.')
            if start>0 or end<r['duration']-.001:r.update(trim_start=start,trim_end=end)
        result.append(r)
    return result

def kept_duration(row):return row.get('trim_end',row['duration'])-row.get('trim_start',0)

def trailing_interval(text,prefix,window,eof_slack=0):
    starts=re.findall(prefix+r'_start:\s*([0-9.]+)',text)
    ends=re.findall(prefix+r'_end:\s*([0-9.]+)',text)
    if not starts:return None
    start=float(starts[-1])
    if ends and float(ends[-1])>start:
        if prefix=='freeze':
            # Key-frame-only scans report the freeze end at the last key frame; accept it when that is within eof_slack of the window end.
            if not eof_slack or float(ends[-1])<window-eof_slack:return None
        # silence end is reported at EOF as well; accept only a trailing interval.
        elif float(ends[-1])<window-1.5:return None
    return start

def analyze(ffmpeg,row,lookback,min_idle,log,stop,update,register):
    """Scan the file tail; when a freeze/silence reaches the window start, widen the window until its real start is inside."""
    look=float(lookback)
    while True:
        result=_analyze_window(ffmpeg,row,look,min_idle,log,stop,update,register)
        offset=result['window_start']
        touches=any(result[k] is not None and result[k]-offset<1.5 for k in ('freeze_start','silence_start'))
        if not touches or offset<=0 or look>=row['duration']:return result
        look=min(row['duration'],look*2)

def _analyze_window(ffmpeg,row,lookback,min_idle,log,stop,update,register):
    offset=max(0,row['duration']-lookback);window=row['duration']-offset
    # Long windows read key frames only (a freeze is >= min_idle seconds, far longer than a GOP; this also keeps per-file cost low); short ones keep exact 1 fps sampling.
    sparse=window>600
    modes=[('영상 정지','freeze',['-map','0:v:0','-vf',('' if sparse else 'fps=1,')+f'scale=160:-2,freezedetect=n=-50dB:d={min_idle}','-an'])]
    audio_count=sum(s['codec_type']=='audio' for s in row['streams'])
    for i in range(audio_count):modes.append((f'오디오 {i+1} 무음','silence'+str(i),['-map',f'0:a:{i}','-af',f'silencedetect=noise=-45dB:d={min_idle}','-vn']))
    intervals={}
    for label,prefix,filters in modes:
        if stop.is_set():raise RuntimeError('끝부분 검사 중지됨')
        stage_log=Path(str(log)+'.'+prefix)
        command=[ffmpeg,'-hide_banner','-nostdin','-v','info',*(['-skip_frame','nokey'] if sparse and prefix=='freeze' else []),'-ss',str(offset),'-i',str(pathfit.fit_existing(row['path'])),'-t',str(window),*filters,'-progress','pipe:1','-nostats','-f','null','-']
        options={'creationflags':subprocess.CREATE_NO_WINDOW} if __import__('os').name=='nt' else {}
        with stage_log.open('w',encoding='utf-8') as errors:
            proc=subprocess.Popen(command,stdout=subprocess.PIPE,stderr=errors,text=True,encoding='utf-8',errors='replace',**options);register(proc)
            try:
                for line in proc.stdout:
                    if line.startswith('out_time_us='):
                        try:update(label,min(100,max(0,float(line.split('=')[1])/1e6/window*100)))
                        except ValueError:pass
                    if stop.is_set():proc.terminate();break
                code=proc.wait(timeout=15)
                if stop.is_set():raise RuntimeError('끝부분 검사 중지됨')
                if code:raise RuntimeError('끝부분 검사 실패: '+str(stage_log))
            finally:
                if proc.poll() is None:proc.kill();proc.wait()
                proc.stdout.close();register(None)
        intervals[prefix]=trailing_interval(stage_log.read_text(encoding='utf-8'),'silence' if prefix.startswith('silence') else prefix,window,30 if sparse and prefix=='freeze' else 0)
    freeze=intervals.get('freeze')
    audio_starts=[intervals.get('silence'+str(i)) for i in range(audio_count)]
    all_silent=bool(audio_starts) and all(v is not None for v in audio_starts)
    silence=max(audio_starts) if all_silent else None
    starts=[s for s in (freeze,silence) if s is not None]
    result={'window_start':offset,'window_end':row['duration'],'freeze_start':None if freeze is None else offset+freeze,'silence_start':None if silence is None else offset+silence,'suggested_end':None,'both':freeze is not None and silence is not None,'all_audio_silent':all_silent,'note':'무음/정지는 강의 종료의 증거가 아닙니다. 영상·소리를 확인한 뒤 유지 구간을 승인하세요. 무음은 모든 오디오 트랙 기준입니다. 자동 적용도 강의 종료를 보장하지는 않습니다.'}
    if starts:
        end=min(row['duration'],offset+max(starts)+5)
        if row['duration']-end>=max(1,min_idle-5):result['suggested_end']=end
    return result
