"""Encoder-specific defaults and FFmpeg options, shared by UI/queue/validation."""
import sys

def entry(label,codec,kind='bitrate',bitrate=2500,crf=26,preset='',platform='all',ffmpeg=None,max_size=None,hwaccel=None):
    return dict(label=label,codec=codec,kind=kind,bitrate=bitrate,crf=crf,preset=preset,platform=platform,ffmpeg=ffmpeg,container='mov' if codec=='prores' else 'matroska',extension='mov' if codec=='prores' else 'mkv',max_size=max_size,hwaccel=hwaccel)
SPECS={
 'hevc_videotoolbox':entry('Apple VT HEVC 하드웨어','hevc',platform='darwin'),
 'h264_videotoolbox':entry('Apple VT H.264 하드웨어','h264',bitrate=6000,platform='darwin'),
 'h264_videotoolbox_sw':entry('Apple VT H.264 소프트웨어','h264',bitrate=6000,platform='darwin',ffmpeg='h264_videotoolbox'),
 'prores_videotoolbox':entry('Apple VT ProRes 하드웨어','prores','prores',platform='darwin'),
 'prores_videotoolbox_sw':entry('Apple VT ProRes 소프트웨어','prores','prores',platform='darwin',ffmpeg='prores_videotoolbox'),
 'libx265':entry('HEVC / x265 소프트웨어','hevc','crf',preset='medium'),
 'libx264':entry('H.264 / x264 소프트웨어','h264','crf',crf=24,preset='veryfast'),  # Mac default (manual, mono AAC): 2h42m lecture 704MB -> 406MB
 'libaom-av1':entry('AOM AV1 소프트웨어','av1','crf',crf=32,preset='6'),
 'libsvtav1':entry('SVT-AV1 소프트웨어','av1','crf',crf=32,preset='8'),
 'prores_ks':entry('ProRes 소프트웨어 (FFmpeg)','prores','prores'),
}
for api,label in [('nvenc','NVIDIA NVENC'),('qsv','Intel QSV'),('amf','AMD AMF')]:
 for codec,title,rate in [('hevc','HEVC',2500),('h264','H.264',6000),('av1','AV1',2000)]:
  SPECS[codec+'_'+api]=entry(label+' '+title,codec,bitrate=rate,preset='p4' if api=='nvenc' else 'medium' if api=='qsv' else 'balanced',platform='win32')
# Quality-targeted NVENC HEVC (VBR CQ, b:v 0) for lecture archives. A separate key keeps
# existing hevc_nvenc bitrate jobs unchanged. Larger than 1080p sources are fitted into
# 1920x1080 (1080x1920 for portrait) and decoding uses CUDA when available, falling back to CPU.
# Apple Silicon counterpart: VideoToolbox HEVC constant quality (-q:v 1-100, higher is better),
# hardware only, VideoToolbox decode, same 1080p ceiling. Default 55 chosen from M4 5-minute previews (50:36.7, 55:39.8, 60:46.1 MiB).
SPECS['hevc_quality_videotoolbox']=entry('Apple VT HEVC 화질(q:v) · 1080p 이하','hevc','vtq',crf=55,platform='darwin',ffmpeg='hevc_videotoolbox',max_size=(1920,1080),hwaccel='videotoolbox')
SPECS['hevc_cq_nvenc']=entry('NVIDIA NVENC HEVC 화질(CQ) · 1080p 이하','hevc','cq',crf=32,preset='p5',platform='win32',ffmpeg='hevc_nvenc',max_size=(1920,1080),hwaccel='cuda')

def fit_size(width,height,max_size):
    """Even output size that fits max_size (rotated for portrait); None when no downscale is needed."""
    if not max_size or not width or not height:return None
    box=max_size if width>=height else (max_size[1],max_size[0])
    ratio=min(box[0]/width,box[1]/height)
    if ratio>=1:return None
    return [max(2,int(round(width*ratio/2))*2),max(2,int(round(height*ratio/2))*2)]

def spec(encoder):
    if encoder not in SPECS:raise ValueError('지원하지 않는 코덱/인코더입니다.')
    return SPECS[encoder]

def settings(encoder,bitrate=None,crf=None,preset=None,prores_profile=2):
    s=spec(encoder);bitrate=s['bitrate'] if bitrate is None else int(bitrate);crf=s['crf'] if crf is None else int(crf)
    preset=s['preset'] if preset is None else str(preset);prores_profile=int(prores_profile)
    if not 100<=bitrate<=100000:raise ValueError('비트레이트는 100–100000 kbps입니다.')
    if not ((1<=crf<=100) if s['kind']=='vtq' else 0<=crf<=(63 if s['codec']=='av1' else 51)):raise ValueError('코덱의 화질 값 범위를 확인하세요.')
    if not 0<=prores_profile<=5:raise ValueError('ProRes 프로파일 범위를 확인하세요.')
    allowed=(('ultrafast','superfast','veryfast','faster','fast','medium','slow','slower','veryslow') if encoder in ('libx264','libx265') else tuple(str(i) for i in range(9)) if encoder=='libaom-av1' else tuple(str(i) for i in range(14)) if encoder=='libsvtav1' else tuple('p'+str(i) for i in range(1,8)) if encoder.endswith('_nvenc') else ('veryfast','faster','fast','medium','slow','slower','veryslow') if encoder.endswith('_qsv') else ('speed','balanced','quality') if encoder.endswith('_amf') else ('',))
    if preset not in allowed:raise ValueError('선택한 인코더에서 지원하지 않는 속도 설정입니다.')
    return dict(bitrate=bitrate,crf=crf,preset=preset,prores_profile=prores_profile)

def video_options(job):
    encoder=job['encoder'];s=spec(encoder);p=job.get('prores_profile',2);preset=job.get('preset',s['preset'])
    pixel=('ayuv64le' if p>=4 else 'p210le') if s['codec']=='prores' and 'videotoolbox' in encoder else ('yuva444p10le' if p>=4 else 'yuv422p10le') if s['codec']=='prores' else 'nv12' if encoder.endswith('_qsv') else 'yuv420p'
    args=['-c:v',s['ffmpeg'] or encoder,'-pix_fmt',pixel]
    if job.get('smart_rate'):
        from smart_compression import options
        args+=options(job)
    elif s['kind']=='prores':args+=['-profile:v',str(p)]
    elif s['kind']=='cq':args+=['-rc','vbr','-cq',str(job['crf']),'-b:v','0']
    elif s['kind']=='vtq':args+=['-q:v',str(job['crf'])]
    elif s['kind']=='crf':
        args+=['-crf',str(job['crf'])]
        if encoder=='libx265':args+=['-preset',preset,'-x265-params','log-level=error:pools=4']
        elif encoder=='libx264':args+=['-preset',preset,'-threads','4']
        elif encoder=='libaom-av1':args+=['-b:v','0','-cpu-used',preset,'-row-mt','1','-threads','4','-lag-in-frames','0']
        elif encoder=='libsvtav1':args+=['-b:v','0','-preset',preset,'-svtav1-params','lp=4']
    else:args+=['-b:v',str(job['bitrate'])+'k']
    if 'videotoolbox' in encoder:
        args+=['-allow_sw','1' if encoder.endswith('_sw') else '0']
        if encoder.endswith('_sw'):args+=['-require_sw','1']
    elif encoder.endswith('_nvenc'):
        args+=['-preset',preset,'-bf','0']
        if job.get('gpu_index') is not None:args+=['-gpu',str(job['gpu_index'])]
    elif encoder.endswith('_qsv'):args+=['-preset',preset]
    elif encoder.endswith('_amf'):args+=['-quality',preset]
    return args

def profiles(encoders,platform=None):
    platform=platform or sys.platform
    return {key:dict(value,available=(value['platform'] in ('all',platform) and (value['ffmpeg'] or key) in encoders)) for key,value in SPECS.items()}
