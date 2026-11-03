"""Readable portable output names; identifiers remain internal to jobs/logs."""
import re,string,unicodedata
from pathlib import Path

import pathfit

def stem_for(source,template='{name}',index=1,mode='압축',extension='mkv'):
    if not isinstance(template,str) or not template.strip():raise ValueError('저장 이름 규칙을 입력하세요. 기본값은 {name}입니다.')
    if not isinstance(index,int) or not 1<=index<=1000000:raise ValueError('파일 순번 범위를 확인하세요.')
    if len(template)>500:raise ValueError('저장 이름 규칙은 500자 이하로 입력하세요.')
    values={'name':Path(source).stem,'n':str(index),'mode':mode}
    try:
        for _,field,spec,conversion in string.Formatter().parse(template):
            if field is not None and (field not in values or spec or conversion):raise ValueError()
        value=template.format(**values).strip()
    except (ValueError,KeyError,IndexError):raise ValueError('이름 규칙을 확인하세요. 변수는 {name}, {n}, {mode}입니다. 중괄호 문자는 {{제목}}처럼 두 번 쓰세요. 괄호를 닫거나 간편 입력 버튼을 사용하세요.') from None
    if template.lower().endswith(('.mkv','.mov')):value=value[:-4]
    elif template.lower().endswith(('.mp4','.avi')):raise ValueError('확장자 없이 이름을 입력하세요. 선택 코덱에 맞춰 .mkv 또는 .mov를 자동 추가합니다.')
    if template=='{name}' and mode!='압축':value+='-'+mode
    # Source names valid on Mac can contain characters forbidden on Windows.
    value=re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f]','_',value).rstrip(' .')
    if not value or value in ('.','..'):raise ValueError('사용할 수 없는 저장 이름입니다.')
    if re.fullmatch(r'(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?',value,re.I):value='_'+value
    return value

def key(name):return unicodedata.normalize('NFC',name).casefold()

class _Names(set):
    """Occupied names. ``unlisted`` is True when the folder could not be listed (a share can answer EINVAL for a
    whole folder); names are then checked one by one with a direct stat instead."""
    unlisted=False

def occupied_names(output,reserved):
    output=Path(output)
    occupied=_Names()
    try:
        names=pathfit.list_names(output)
    except OSError:
        names=None;occupied.unlisted=True
    if names is not None:occupied.update(key(name) for name in names)
    occupied.update(key(Path(p).name) for p in reserved if Path(p).parent==output)
    return occupied

def _taken(output,name,occupied):
    if key(name) in occupied:return True
    if getattr(occupied,'unlisted',False):
        try:return Path(pathfit.fit_existing(output/name)).exists()
        except OSError:return True   # cannot tell: pick another name rather than risk overwriting
    return False

def allocate(output,stem,reserved,occupied=None,extension="mkv"):
    output=Path(output)
    # Leave room for extension, collision numbers, and .partial/.segments sidecars.
    budget=200
    while len(stem.encode('utf-8'))>budget:stem=stem[:-1]
    if __import__('os').name=='nt':
        available=240-len(str(output).encode('utf-16-le'))//2-30
        if available<8:raise ValueError('출력 폴더 경로가 너무 깁니다. 더 짧은 출력 경로를 선택하세요.')
        while len(stem.encode('utf-16-le'))//2>available:stem=stem[:-1]
    stem=stem.rstrip(' .')
    if occupied is None:occupied=occupied_names(output,reserved)
    for number in range(1,1000001):
        name=stem+('' if number==1 else f' ({number})')+'.'+extension
        if not any(_taken(output,name+suffix,occupied) for suffix in ('','.partial','.segments')):
            occupied.add(key(name))
            return output/name
    raise ValueError('중복 이름이 너무 많습니다. 다른 저장 이름을 선택하세요.')
