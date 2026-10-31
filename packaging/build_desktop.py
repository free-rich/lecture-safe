"""Build on the destination OS. FFmpeg/ffprobe are included, never downloaded at runtime."""
import argparse, hashlib, json, os, platform, shutil, subprocess, sys
from pathlib import Path
root=Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser();p.add_argument('--ffmpeg',default=os.environ.get('FFMPEG') or shutil.which('ffmpeg'));p.add_argument('--ffprobe',default=os.environ.get('FFPROBE') or shutil.which('ffprobe'));p.add_argument('--destination',type=Path,default=root/'dist');p.add_argument('--work',type=Path,default=root/'build');a=p.parse_args()
if not a.ffmpeg or not a.ffprobe:p.error('Provide FFmpeg and ffprobe paths (same build); see DESKTOP.md')
if sys.platform=='win32':
    encoders=subprocess.check_output([a.ffmpeg,'-hide_banner','-encoders'],text=True,encoding='utf-8',errors='replace')
    if 'hevc_nvenc' not in encoders:raise RuntimeError('Windows FFmpeg must include hevc_nvenc')
for tool in (a.ffmpeg,a.ffprobe):subprocess.run([tool,'-version'],stdout=subprocess.DEVNULL,check=True)
licenses=a.work/'third-party';licenses.mkdir(parents=True,exist_ok=True)
for tool in (a.ffmpeg,a.ffprobe):
 name=Path(tool).stem
 (licenses/(name+'-version.txt')).write_bytes(subprocess.check_output([tool,'-version'],stderr=subprocess.STDOUT))
 (licenses/(name+'-license.txt')).write_bytes(subprocess.check_output([tool,'-L'],stderr=subprocess.STDOUT))
(licenses/'NOTICE.md').write_text('FFmpeg/ffprobe are separate GPL programs. Their exact version and build configuration are recorded beside this notice. Source: https://ffmpeg.org/download.html ; https://github.com/FFmpeg/FFmpeg . The application source is available in its private project repository. Re-distribution of binaries requires the corresponding third-party license/source obligations; consult the license notices before distributing outside your organization.\n')
command=[sys.executable,'-m','PyInstaller','--noconfirm','--clean','--windowed','--onedir','--name','Lecture Safe','--distpath',str(a.destination),'--workpath',str(a.work/'pyinstaller'),'--specpath',str(a.work),'--add-data',str(root/'dashboard.html')+os.pathsep+'.','--add-data',str(licenses)+os.pathsep+'licenses','--add-data',str(root/'LICENSE')+os.pathsep+'licenses','--add-binary',str(Path(a.ffmpeg).resolve())+os.pathsep+'tools','--add-binary',str(Path(a.ffprobe).resolve())+os.pathsep+'tools','--collect-all','webview','--exclude-module','PyQt5','--exclude-module','PyQt6','--exclude-module','PySide2','--exclude-module','pythonnet','--exclude-module','clr','--exclude-module','clr_loader']
command+=['--add-data',str(root/'file-picker.js')+os.pathsep+'.','--add-data',str(root/'manual.html')+os.pathsep+'.','--add-data',str(root/'manual-images')+os.pathsep+'manual-images','--add-data',str(root/'automation-ui.js')+os.pathsep+'.','--add-data',str(root/'assets')+os.pathsep+'assets','--icon',str(root/'assets'/('lecture-safe.icns' if sys.platform=='darwin' else 'lecture-safe.ico'))]
if sys.platform=='win32':
    command+=['--contents-directory','r','--hidden-import','PySide6.QtWebEngineWidgets','--hidden-import','PySide6.QtWebEngineCore','--hidden-import','PySide6.QtWebChannel','--exclude-module','webview.platforms.winforms','--exclude-module','webview.platforms.edgechromium']
else:command+=['--exclude-module','PySide6']
if sys.platform=='darwin':command+=['--osx-bundle-identifier','io.lecturesafe.desktop','--target-arch',platform.machine()]
command+=[str(root/'desktop.py')]
command+=['--add-data',str(root/'maintenance-ui.js')+os.pathsep+'.']
for extra in ('queue-control-ui.js','progress_live.html'):command+=['--add-data',str(root/extra)+os.pathsep+'.']
build_env=dict(os.environ,PYINSTALLER_CONFIG_DIR=str(a.work/'cache'))
if sys.platform=='win32':
    # Foreign Poppler/Conda ICU DLLs on PATH can shadow Windows' system ICU,
    # which Qt needs. Restrict dependency discovery to Python and Windows;
    # PyInstaller's Qt hooks add the selected binding's own DLL directories.
    windows=Path(os.environ['SystemRoot'])
    build_env['PATH']=os.pathsep.join(dict.fromkeys(str(p) for p in (
        Path(sys.executable).parent,Path(sys.base_prefix),windows/'System32',windows)))
subprocess.run(command,check=True,cwd=root,env=build_env)
if sys.platform=='darwin':
    import tempfile
    with tempfile.TemporaryDirectory(prefix='lecture-safe-signing-') as staging:
        bundle=Path(staging)/'Lecture Safe.app'
        subprocess.run(['ditto','--noextattr','--norsrc',str(a.destination/'Lecture Safe.app'),str(bundle)],check=True)
        # Cloud-synced workspaces may materialize AppleDouble sidecars. They are
        # not application resources and can invalidate nested framework seals.
        for sidecar in bundle.rglob('._*'):
            if sidecar.is_file() and sidecar.read_bytes()[:4]==b'\x00\x05\x16\x07':sidecar.unlink()
        subprocess.run(['xattr','-cr',str(bundle)],check=True)
        subprocess.run(['codesign','--force','--deep','--sign','-',str(bundle)],check=True)
        subprocess.run(['codesign','--verify','--deep','--strict',str(bundle)],check=True)
        archive=a.destination/('Lecture-Safe-macOS-'+platform.machine()+'.zip')
        subprocess.run(['ditto','-c','-k','--keepParent','--norsrc','--noextattr',str(bundle),str(archive)],check=True)
        # Validate the delivered archive, not just the pre-archive bundle.
        unpacked=Path(staging)/'unpacked';unpacked.mkdir()
        subprocess.run(['ditto','-x','-k',str(archive),str(unpacked)],check=True)
        subprocess.run(['codesign','--verify','--deep','--strict',str(unpacked/'Lecture Safe.app')],check=True)
if sys.platform=='win32':
    paths=[len(str(p.relative_to(a.destination/'Lecture Safe'))) for p in (a.destination/'Lecture Safe').rglob('*') if p.is_file()]
    assert max(paths)<=140, 'Packaged paths exceed safe short-install limit'
    print('Longest relative Windows path:',max(paths))
    assert not list((a.destination/'Lecture Safe').rglob('Python.Runtime.dll')), 'CLR must not be bundled'
    assert list((a.destination/'Lecture Safe').rglob('QtWebEngineProcess.exe')), 'Missing Qt browser subprocess'
print('Built native desktop app at',a.destination)
