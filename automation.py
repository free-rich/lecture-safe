"""Editable virtual groups. Definitions never move media or mutate active queue jobs."""
import copy
import uuid
from pathlib import Path


def natural(value):
    import re
    return [int(x) if x.isdigit() else x.casefold() for x in re.split(r'(\d+)',str(value))]


def chapter(path):
    import re
    match=re.search(r'(?:챕터|chapter|ch|제)\s*[-_ ]?\s*(\d+)(?:\s*[장강])?',Path(path).stem,re.I)
    return ('챕터 '+match[1]) if match else ''


class GroupLibrary:
    def __init__(self,scheduler):
        self.s=scheduler
        self.s.data.setdefault('library',[])

    def find(self,gid):
        item=next((g for g in self.s.data['library'] if g['id']==gid),None)
        if item is None:raise ValueError('그룹이 삭제되었거나 없습니다. 목록을 새로고침한 뒤 대상을 다시 선택하거나 새로 저장하세요.')
        return item

    def save(self,name='',files=None,merge=True,approved=False,normalize=False,tail_policy='off',options=None,gid=None,output='',**unused):
        from scheduling import identity,EXTENSIONS,OPTIONS
        if tail_policy not in ('off','review','auto'):raise ValueError('끝부분 검사 규칙을 확인하세요.')
        if not files or not isinstance(files,list) or len(files)!=len(set(files)):raise ValueError('중복 없이 파일을 선택하세요.')
        rows=[identity(p) for p in files]
        if any(Path(r['path']).suffix.lower() not in EXTENSIONS for r in rows):raise ValueError('영상 파일만 그룹에 넣으세요.')
        if len({r['path'] for r in rows})!=len(rows):raise ValueError('같은 파일이 중복 선택됐습니다.')
        if set(options or {})-OPTIONS:raise ValueError('지원하지 않는 그룹 변환 설정입니다.')
        output=str(Path(output).expanduser().resolve()) if str(output).strip() else ''
        if output:
            for row in rows:self.s.engine.validate_output(Path(output),Path(row['path']).parent)
            self.s.engine.remember_output(Path(output))
        previous=self.find(gid) if gid else None
        changed=previous and previous['files']!=rows
        # A changed ordered membership needs a fresh explicit approval in this request.
        group=dict(id=gid or uuid.uuid4().hex[:12],name=(str(name).strip() or '새 그룹')[:120],files=rows,merge=merge is True,approved=(approved is True or (bool(previous and previous.get('approved')) and not changed and previous['merge']==(merge is True))),normalize=normalize is True,tail_policy=tail_policy,output=output,options=copy.deepcopy(options or {}),revision=(previous.get('revision',0)+1 if previous else 1))
        if group['merge'] and len(rows)<2:raise ValueError('병합 그룹은 파일 2개 이상이 필요합니다. 개별 압축으로 바꾸세요.')
        if previous:self.s.data['library'][self.s.data['library'].index(previous)]=group
        else:self.s.data['library'].append(group)
        # Existing running/queued snapshots are immutable. New preparations use the revision.
        for schedule in self.s.data['schedules']:
            if gid and gid in schedule.get('group_ids',[]):
                for candidate in schedule['groups']:
                    if candidate.get('library_id')==gid and candidate['status'] in ('review','approved','failed','tail_review'):
                        candidate.update(status='superseded',error='그룹 수정됨 · 다음 준비에서 새 구성을 사용합니다.')
                schedule['requested']=False
        self.s.save();return copy.deepcopy(group)

    def remove(self,gid,cancel_pending=False):
        group=self.find(gid)
        if cancel_pending:self.s.cancel_pending(library_id=gid)
        self.s.data['library'].remove(group)
        for schedule in self.s.data['schedules']:
            if gid in schedule.get('group_ids',[]):
                schedule['group_ids'].remove(gid)
                for candidate in schedule['groups']:
                    if candidate.get('library_id')==gid and candidate['status'] in ('review','approved','failed','tail_review'):candidate.update(status='superseded',error='그룹 삭제됨 · 등록된 작업/원본은 유지')
        self.s.save();return {'ok':True}

    def split(self,gid,paths,name='',approved=False):
        original=self.find(gid);chosen=set(paths)
        rows=original['files']
        if not chosen or not chosen<{r['path'] for r in rows}:raise ValueError('일부 파일을 선택해 그룹을 나누세요.')
        left=[r['path'] for r in rows if r['path'] not in chosen];right=[r['path'] for r in rows if r['path'] in chosen]
        args={k:original.get(k) for k in ('normalize','tail_policy','options','output')}
        # Both resulting memberships are unapproved; no silent merge after a split.
        self.save(gid=gid,name=original['name'],files=left,merge=original['merge'] and len(left)>1,approved=False,**args)
        return self.save(name=name or original['name']+' — 분리',files=right,merge=original['merge'] and len(right)>1,approved=approved,**args)
