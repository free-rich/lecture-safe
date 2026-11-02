"""Metadata-based completion history, independent of queue removal."""
from pathlib import Path
import json
import pathfit

def stamp(path):
    s=Path(pathfit.fit_existing(path)).stat();return {'size':s.st_size,'mtime_ns':s.st_mtime_ns}

class Completed:
    def __init__(self,path):
        self.path=Path(path)
        self.data=json.loads(self.path.read_text(encoding='utf-8')) if self.path.exists() else {'sources':{},'jobs':[]}
        self.seen=set(self.data['jobs'])
    def capture(self,jobs):
        changed=False
        for j in jobs:
            if j['id'] in self.seen or j.get('status')!='done' or j.get('sample') or j.get('verified')!='duration+streams+full_decode':continue
            try:out=stamp(j['output'])
            except OSError:continue
            if out['size']!=j.get('result_bytes') or (j.get('finished_at') and out['mtime_ns']/1e9>j['finished_at']+2):continue
            for source in j['sources']:
                if all(k in source for k in ('path','size','mtime_ns')):
                    self.data['sources'][source['path']]={'source':{k:source[k] for k in ('size','mtime_ns')},'output':j['output'],'result':out}
            self.seen.add(j['id']);changed=True
        if changed:
            from engine import atomic_json
            self.data['jobs']=sorted(self.seen);atomic_json(self.path,self.data)
    def matches(self,path):
        r=self.data['sources'].get(str(path))
        if not r:return False
        try:return stamp(path)==r['source'] and stamp(r['output'])==r['result']
        except OSError:return False
