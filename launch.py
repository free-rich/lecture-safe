"""Portable launcher. Honors FFMPEG/FFPROBE; requires no pip packages."""
import os, shutil, subprocess, sys
from pathlib import Path
base=Path(__file__).resolve().parent
local=base.parent.parent/'work/darwin_arm64'
ff=os.environ.get('FFMPEG') or shutil.which('ffmpeg') or (str(local/'ffmpeg') if sys.platform=='darwin' and (local/'ffmpeg').exists() else None)
fp=os.environ.get('FFPROBE') or shutil.which('ffprobe') or (str(local/'ffprobe') if sys.platform=='darwin' and (local/'ffprobe').exists() else None)
if not ff or not fp:
    print('FFmpeg와 ffprobe가 필요합니다. README.md의 설치 안내를 확인하세요.'); input('Enter 키로 닫기'); sys.exit(1)
sys.exit(subprocess.call([sys.executable,str(base/'app.py'),'--ffmpeg',ff,'--ffprobe',fp,*sys.argv[1:]]))
