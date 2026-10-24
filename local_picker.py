"""Authenticated, local-only path navigation. No media content is served here."""
import os
import re
import string
from pathlib import Path

EXTENSIONS={'.mkv','.mp4','.mov','.webm','.flv','.ts','.m4v'}


def roots():
    if os.name=='nt':
        result=[]
        for letter in string.ascii_uppercase:
            try:
                if Path(letter+':\\').is_dir():result.append({'name':letter+':','path':letter+':\\'})
            except OSError:continue
        return result
    result=[{'name':'홈 폴더','path':str(Path.home())},{'name':'파일 시스템','path':'/'}]
    if Path('/Volumes').is_dir():result.insert(1,{'name':'외장 디스크','path':'/Volumes'})
    return result


def browse(path='',kind='folder',offset=0,query='',show_hidden=False):
    if kind not in ('folder','files'):raise ValueError('폴더 또는 영상 파일을 선택하세요.')
    offset=int(offset)
    if offset<0:raise ValueError('목록 위치를 확인하세요.')
    current=Path(path).expanduser().resolve(strict=True) if str(path).strip() else Path.home()
    if not current.is_dir():raise ValueError('폴더 경로를 지정하세요.')
    items=[]
    try:
        with os.scandir(current) as entries:
            for entry in entries:
                if not show_hidden and entry.name.startswith('.'):continue
                if query and str(query).casefold() not in entry.name.casefold():continue
                try:
                    folder=entry.is_dir()
                    if not folder and (kind=='folder' or Path(entry.name).suffix.lower() not in EXTENSIONS or not entry.is_file()):continue
                    items.append({'name':entry.name,'path':str(current/entry.name),'directory':folder})
                except OSError:continue
    except PermissionError:raise ValueError('이 폴더를 읽을 권한이 없습니다. 다른 폴더를 선택하거나 OS 접근 권한을 확인하세요.')
    items.sort(key=lambda r:(not r['directory'],r['name'].casefold()))
    return {'path':str(current),'parent':str(current.parent) if current.parent!=current else None,'roots':roots(),'items':items[offset:offset+200],'offset':offset,'total':len(items),'more':offset+200<len(items)}


def create_folder(path,name):
    parent=Path(path).expanduser().resolve(strict=True)
    name=str(name).strip()
    if not parent.is_dir() or not name or name in ('.','..') or len(name)>120 or re.search(r'[<>:"/\\|?*\x00-\x1f]',name) or name.endswith(('.', ' ')):
        raise ValueError('새 폴더 이름은 경로 구분자·금지 문자 없이 입력하세요.')
    if name.split('.')[0].upper() in {'CON','PRN','AUX','NUL',*[f'COM{i}'for i in range(1,10)],*[f'LPT{i}'for i in range(1,10)]}:raise ValueError('운영체제 예약 이름은 사용할 수 없습니다.')
    target=parent/name
    target.mkdir()  # No overwrite, deletion, or recursive creation.
    return {'path':str(target)}
