"""Compare linked wasm32 host interfaces. Engine validation remains mandatory."""
from io import BytesIO
from pathlib import Path


class Reader(BytesIO):
    def take(self,n):
        value=self.read(n)
        if len(value)!=n:
            raise ValueError('truncated Wasm metadata')
        return value

    def byte(self):
        return self.take(1)[0]

    def number(self):
        n=0
        for shift in range(0,35,7):
            b=self.byte()
            n|=(b&127)<<shift
            if b<128 and n<1<<32:
                return n
        raise ValueError('invalid Wasm u32')

    def name(self):
        return self.take(self.number()).decode('utf8')

    def value(self):
        t=self.byte()
        if t not in (0x7f,0x7e,0x7d,0x7c,0x7b,0x70,0x6f):
            raise ValueError('unsupported Wasm value type')
        return t

    def limits(self):
        flags=self.number()
        if flags not in (0,1,3):
            raise ValueError('unsupported Wasm limits')
        return flags,self.number(),self.number() if flags&1 else None

    def initializer(self):
        # Only scalar constants and simple references occur in these links.
        op=self.byte()
        if op in (0x41,0x42,0x23,0xd0,0xd2):
            for _ in range(10):
                if self.byte()<128:
                    break
        elif op in (0x43,0x44):
            self.take(4 if op==0x43 else 8)
        else:
            raise ValueError('unsupported Wasm global initializer')
        if self.byte()!=11:
            raise ValueError('unsupported Wasm expression')


def interface(path):
    """Resolve type indices before comparison, skipping code, data and custom sections."""
    types=[]
    spaces=[[],[],[],[],[]]
    imports=[]
    exports=[]
    seen=set()
    with Path(path).open('rb') as stream:
        if stream.read(8)!=b'\0asm\1\0\0\0':
            raise ValueError('expected a linked Wasm v1 module')
        while section:=stream.read(1):
            tag=section[0]
            pos=stream.tell()
            header=Reader(stream.read(5))
            size=header.number()
            stream.seek(pos+header.tell())
            if tag not in (1,2,3,4,5,6,7,13):
                stream.seek(size,1)
                continue
            if tag in seen or size>16*1024*1024:
                raise ValueError('invalid Wasm interface section')
            seen.add(tag)
            r=Reader(stream.read(size))
            for _ in range(r.number()):
                if tag==1:
                    if r.byte()!=0x60:
                        raise ValueError('expected a function type')
                    types.append(tuple(tuple(r.value() for _ in range(r.number())) for _ in range(2)))
                    continue
                if tag==7:
                    name,kind,index=r.name(),r.byte(),r.number()
                    exports.append((name,kind,spaces[kind][index]))
                    continue
                if tag==2:
                    module,name,kind=r.name(),r.name(),r.byte()
                else:
                    kind=4 if tag==13 else tag-3
                if kind==0:
                    signature=types[r.number()]
                elif kind==1:
                    signature=(r.value(),r.limits())
                elif kind==2:
                    signature=r.limits()
                elif kind==3:
                    signature=(r.value(),r.byte())
                    if tag==6:
                        r.initializer()
                elif kind==4:
                    signature=(r.byte(),types[r.number()])
                else:
                    raise ValueError('unsupported Wasm import kind')
                spaces[kind].append(signature)
                if tag==2:
                    imports.append((module,name,kind,signature))
            if r.tell()!=size:
                raise ValueError('inconsistent Wasm metadata')
    return imports,exports


def check_abi(original,linked,*,grow_indirect_table=False):
    old_in,old_out=interface(original)
    new_in,new_out=interface(linked)
    if old_in!=new_in:
        raise ValueError('Wasm import signature changed')
    for old,new in zip(old_out,new_out,strict=True):
        if old==new:
            continue
        if grow_indirect_table and old[:2]==new[:2]==('__indirect_function_table',1):
            # Emscripten may append new function slots while relinking.
            t,(flags,low,high)=old[2]
            u,(mode,start,end)=new[2]
            if t==u==0x70 and flags==mode==1 and low==high<=start==end:
                continue
        raise ValueError('Wasm export signature changed: '+old[0])
