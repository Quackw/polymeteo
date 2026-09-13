import os,sys,json,gzip,tarfile,hashlib,io,time
from pathlib import Path
root=Path('/opt/polymeteo_executor/data');rows=[]
def add(t,name,raw):
 info=tarfile.TarInfo(name);info.size=len(raw);info.mode=0o600;t.addfile(info,io.BytesIO(raw))
class Reader:
 def __init__(self,f):self.f=f;self.h=hashlib.sha256()
 def read(self,n):
  b=self.f.read(n);self.h.update(b);return b
started=time.time()
with gzip.GzipFile(fileobj=sys.stdout.buffer,mode='wb',compresslevel=1,mtime=0) as gz:
 with tarfile.open(fileobj=gz,mode='w|') as t:
  for base,dirs,files in os.walk(root):
   if len(Path(base).relative_to(root).parts)>=2:dirs[:]=[]
   for name in sorted(files):
    p=Path(base)/name
    if p.suffix not in ('.json','.jsonl'):continue
    row=dict(path=str(p),status='UNVERIFIED');rows.append(row)
    try:
     with p.open('rb') as f:
      before=os.fstat(f.fileno());limit=before.st_size;row['initial_bytes']=limit
      if p.suffix=='.json':
       if limit>32*1024*1024:
        # Stream large immutable JSON; validate its syntax locally after transfer.
        info=tarfile.TarInfo(str(p).lstrip('/'));info.size=limit;info.mode=0o600;reader=Reader(f);t.addfile(info,reader)
        after=os.fstat(f.fileno())
        if (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):row['status']='CHANGED_JSON';continue
        row.update(status='VERIFIED_LARGE_JSON',bytes=limit,sha256=reader.h.hexdigest());continue
       raw=f.read(limit+1);json.loads(raw);after=os.fstat(f.fileno())
       if (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):row['status']='CHANGED_JSON';continue
       add(t,str(p).lstrip('/'),raw);row.update(status='VERIFIED_JSON',bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest())
      else:
       tail=min(limit,1024*1024);f.seek(limit-tail);b=f.read(tail);pos=b.rfind(b'\n')
       if limit and pos<0:row['status']='NO_COMPLETE_LINE_WITHIN_TAIL';continue
       end=limit-tail+pos+1 if limit else 0;f.seek(0)
       info=tarfile.TarInfo(str(p).lstrip('/'));info.size=end;info.mode=0o600;reader=Reader(f);t.addfile(info,reader)
       f.seek(0);h=hashlib.sha256();remain=end
       while remain:
        b=f.read(min(remain,1024*1024))
        if not b:raise ValueError('TRUNCATED_DURING_CAPTURE')
        h.update(b);remain-=len(b)
       if h.hexdigest()!=reader.h.hexdigest():row['status']='PREFIX_CHANGED';continue
       row.update(status='VERIFIED_PREFIX',bytes=end,sha256=h.hexdigest(),excluded_tail_bytes=limit-end)
    except Exception as e:row.update(status='ERROR',error=type(e).__name__)
  add(t,'capture-manifest.json',json.dumps(dict(started_at=started,finished_at=time.time(),scope='data JSON/JSONL depth2; individually consistent, not cross-file atomic',files=rows),sort_keys=True).encode())
