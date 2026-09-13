"""Read ladder JSON one row at a time and share byte-equivalent row contexts.

Does not filter fields, stations or observations. Returned value compares equal
with json.load. Consumers must treat shared nested contexts as read-only.
"""
import hashlib
import json
import os


class Reader:
    def __init__(self,stream,chunk=65536):
        self.stream=stream;self.chunk=chunk;self.buf='';self.end=False
        self.decoder=json.JSONDecoder()
    def more(self):
        s=self.stream.read(self.chunk)
        if not s:self.end=True
        self.buf+=s
    def whitespace(self):
        while True:
            self.buf=self.buf.lstrip(' \t\r\n')
            if self.buf or self.end:return
            self.more()
    def take(self,char):
        self.whitespace()
        if not self.buf.startswith(char):raise ValueError('expected '+char)
        self.buf=self.buf[len(char):]
    def value(self):
        self.whitespace()
        while True:
            try:
                value,end=self.decoder.raw_decode(self.buf)
                # A scalar may end at a chunk boundary in the middle of a number.
                if end==len(self.buf) and not self.end:self.more();continue
                if end<len(self.buf) and self.buf[end] not in ' \t\r\n,:]}':
                    if not self.end:self.more();continue
                    raise ValueError('invalid JSON value suffix')
                self.buf=self.buf[end:];return value
            except json.JSONDecodeError:
                if self.end:raise
                self.more()


def load_ladder(path,*,chunk=65536):
    pools={};stats={'rows':0,'shared_contexts':0}
    def share(row):
        if not isinstance(row,dict):return row
        stats['rows']+=1
        for k,v in row.items():
            if not isinstance(v,(list,dict)):continue
            encoded=json.dumps(v,ensure_ascii=True,separators=(',',':'))
            if len(encoded)<512:continue
            digest=hashlib.sha256(encoded.encode()).digest()
            bucket=pools.setdefault(k,{}).setdefault(digest,[])
            for candidate in bucket:
                if candidate==v:
                    row[k]=candidate;stats['shared_contexts']+=1;break
            else:bucket.append(v)
        return row
    with open(path,encoding='utf-8') as stream:
        before=os.fstat(stream.fileno());r=Reader(stream,chunk);r.take('{');result={}
        r.whitespace()
        if r.buf.startswith('}'):r.take('}')
        else:
            while True:
                key=r.value()
                if not isinstance(key,str):raise ValueError('object key must be string')
                r.take(':');r.whitespace()
                if key=='rows' and r.buf.startswith('['):
                    r.take('[');rows=[];r.whitespace()
                    if r.buf.startswith(']'):r.take(']')
                    else:
                        while True:
                            rows.append(share(r.value()));r.whitespace()
                            if r.buf.startswith(']'):r.take(']');break
                            r.take(',')
                    result[key]=rows
                else:result[key]=r.value()
                r.whitespace()
                if r.buf.startswith('}'):r.take('}');break
                r.take(',')
        r.whitespace()
        if r.buf:raise ValueError('trailing JSON content')
        after=os.fstat(stream.fileno())
        if (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):
            raise ValueError('ladder_input_changed_while_reading')
    return result,stats
