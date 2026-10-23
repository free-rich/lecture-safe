"""Local hardware discovery. Never assume a GPU model from conversation context."""
import csv, functools, hashlib, json, os, platform, shutil, subprocess, sys, uuid
from pathlib import Path

def run(args,timeout=12):
    options={'creationflags':subprocess.CREATE_NO_WINDOW} if os.name=='nt' else {}
    p=subprocess.run(args,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=timeout,**options)
    if p.returncode:raise RuntimeError('Hardware query failed')
    return p.stdout

@functools.lru_cache(maxsize=8)
def discover(ffmpeg):
    info={'platform':sys.platform,'cpu':platform.processor() or platform.machine(),'gpus':[],'nvidia':[],'notes':[]}
    try:
        if sys.platform=='darwin':
            data=json.loads(run(['system_profiler','SPHardwareDataType','SPDisplaysDataType','-json'],20))
            info['cpu']=data.get('SPHardwareDataType',[{}])[0].get('chip_type',info['cpu'])
            info['gpus']=[{'name':r.get('sppci_model',r.get('_name','Apple GPU'))} for r in data.get('SPDisplaysDataType',[])]
        elif sys.platform=='win32':
            script="[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new(); @{cpu=(Get-CimInstance Win32_Processor | Select-Object -First 1 -ExpandProperty Name); gpus=@(Get-CimInstance Win32_VideoController | Select-Object Name,DriverVersion)} | ConvertTo-Json -Compress -Depth 4"
            data=json.loads(run(['powershell.exe','-NoProfile','-NonInteractive','-Command',script],20))
            info['cpu']=data.get('cpu') or info['cpu']
            info['gpus']=[{'name':r.get('Name'),'driver':r.get('DriverVersion')} for r in data.get('gpus',[])]
    except Exception:info['notes'].append('일부 CPU/GPU 정보 조회 불가')
    candidates=[shutil.which('nvidia-smi')]
    if sys.platform=='win32':candidates += [str(Path(os.environ.get('WINDIR','C:/Windows'))/'System32/nvidia-smi.exe'),str(Path(os.environ.get('ProgramFiles','C:/Program Files'))/'NVIDIA Corporation/NVSMI/nvidia-smi.exe')]
    for candidate in candidates:
        if not candidate or not Path(candidate).is_file():continue
        try:
            rows=csv.reader(run([candidate,'--query-gpu=index,name,uuid,driver_version','--format=csv,noheader,nounits']).splitlines())
            for row in rows:
                if len(row)==4 and row[0].strip().isdigit():info['nvidia'].append({'index':int(row[0]),'name':row[1].strip(),'device_id':hashlib.sha256(row[2].strip().encode()).hexdigest()[:16],'driver':row[3].strip()})
            break
        except Exception:info['notes'].append('NVIDIA 장치 조회 불가 · 사용 검사로 확인하세요.')
    info['gpus'].sort(key=lambda r:((r.get('name') or ''),(r.get('driver') or '')))
    info['nvidia'].sort(key=lambda r:r['index'])
    info['cpu_count']=os.cpu_count()
    try:info['ffmpeg']=run([ffmpeg,'-version']).splitlines()[0]
    except Exception:info['ffmpeg']='unknown'
    return info

def environment(state,ffmpeg):
    identity=Path(state)/'machine-id.json'
    if identity.exists():machine=json.loads(identity.read_text(encoding='utf-8'))['id']
    else:
        machine=uuid.uuid4().hex;identity.write_text(json.dumps({'id':machine}),encoding='utf-8')
    info=json.loads(json.dumps(discover(ffmpeg)))
    key=json.dumps({'installation':machine,'hardware':info},sort_keys=True).encode()
    info['id']=hashlib.sha256(key).hexdigest()[:24]
    return info

def storage_id(output):
    if not output:return None
    path=Path(output).expanduser().resolve()
    while not path.exists() and path!=path.parent:path=path.parent
    try:return str(path.stat().st_dev)
    except OSError:return None
