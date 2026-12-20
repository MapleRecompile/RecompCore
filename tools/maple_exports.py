"""Exercise the seven translated WZ COM export pairs without a full game boot."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import struct
from tempfile import TemporaryDirectory

ROOT=Path(__file__).resolve().parents[1]
# Extra generated functions on the empty-cache unload paths. No DLL code or
# data is persisted in the report. Addresses are relative to the guest module.
EXTRA={
    'Canvas.dll':[0x5843,0x12d90,0x24f7,0xb201,0xb259],
    'Gr2D_DX8.dll':[], 'NameSpace.dll':[], 'PCOM.dll':[0x26fc,0xa3a7,0xa3ff,0x10d06,0x10280,0x4fd6],
    'ResMan.dll':[0x1d41,0x5950,0x11e9,0x2c60,0x2d21],
    'Shape2D.dll':[], 'Sound_DX8.dll':[0x399d,0x398a],
}
NAMES=('DllCanUnloadNow','DllGetClassObject')


# Name slot in the five-entry GetProcAddress loop, a concrete consumer,
# and the call through that slot with the caller's stack cleanup.
PCOM={
    'PcCreateObject':(0,'MapleStory.exe',0x40383c,4,'85c07507b8f0010480eb15ff75105668f882bd00ff7508ffd083c410'),
    'PcSerializeObject':(2,'ResMan.dll',0x51004399,2,'8d4dfc51ffd03bc35959'),
    'PcSerializeString':(3,'NameSpace.dll',0x5080dcfd,3,'33c93975100f95c151ff750c8d4dfc51ffd083c40c'),
    'PcRootNameSpace':(4,'MapleStory.exe',0x9f7232,2,'5959'),
}


def check_callers(project,meta):
    import pefile
    root=project/'tools/bin/s3/client'
    hashes={dll:m['sha256'] for dll,m in meta.items()}
    hashes['MapleStory.exe']=json.loads((project/'runtime/v083/boot-seeds.json').read_text())['image_sha256']
    for api,(slot,dll,pc,n,tail) in PCOM.items():
        data=(root/dll).read_bytes()
        if hashlib.sha256(data).hexdigest()!=hashes[dll]:
            raise ValueError('different PCOM caller '+dll)
        with pefile.PE(data=data,fast_load=True) as pe:
            pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_IMPORT']])
            resolver,=[i.address for desc in pe.DIRECTORY_ENTRY_IMPORT for i in desc.imports if i.name==b'GetProcAddress']
            image=pe.get_memory_mapped_image()
            base=pe.OPTIONAL_HEADER.ImageBase
        pack=lambda x:struct.pack('<I',x)
        start=image.index(b'\x8b\x35'+pack(resolver)+bytes.fromhex('578b7c240c68')+
                          pack(base+image.index(b'PcCreateObject\0')))+12
        # Each subsequent push precedes the previous result store.
        pos=start+(0,8,21,34,47)[slot]
        name=struct.unpack_from('<I',image,pos)[0]
        dest=start+(14,27,40,53,61)[slot]
        if (image[name-base:].split(b'\0',1)[0]!=api.encode() or image[dest-1]!=0xa3
                or image[pos+4:pos+5]!=b'\x57' or image[dest-9:dest-7]!=b'\xff\xd6' and slot!=4
                or slot==4 and image[dest-4:dest-2]!=b'\xff\xd6'):
            raise ValueError('unmatched PCOM name '+api)
        before=bytes.fromhex('5650ff15' if slot==4 else 'a1')
        if not image.startswith(before+image[dest:dest+4]+bytes.fromhex(tail),pc-base-len(before)):
            raise ValueError('unmatched PCOM caller '+api)
        if not tail.endswith(('83c4'+f'{4*n:02x}','59'*n)):
            raise ValueError('unmatched PCOM cleanup '+api)


def block_reader(project,prefix=''):
    src=project/'generated/v083/src'
    dispatch=(src/'dispatch.cpp').read_bytes()
    blocks={}
    units={}
    def block(pc):
        label=f'{pc:08x}'
        if pc not in blocks:
            page=label[:4]
            if page not in units:
                units[page]=(src/f'{prefix}boot_{page}.cpp').read_text()
            text=units[page]
            start=text.index('void fn_'+label+'(')
            if f'{{0x{label}u, fn_{label}}},'.encode() not in dispatch:
                raise ValueError('unregistered guest block '+label)
            if 'body_'+label+'(' in text[start:text.index('\n',start)]:
                begin=text.index('static void body_'+label+'(')
                blocks[pc]=text[begin:text.index('\n',start)]
            else:
                blocks[pc]=text[start:text.index('\n}',start)+2]
        return blocks[pc]
    return blocks,block


def extract(project):
    import pefile
    root=project/'tools/bin/s3'
    meta=json.loads((root/'dll-inputs-media.json').read_text())
    check_callers(project,meta)
    images={}
    entries=[]
    blocks,block=block_reader(project)
    for dll,extra in EXTRA.items():
        record=meta[dll]
        data=(root/'client'/dll).read_bytes()
        if hashlib.sha256(data).hexdigest()!=record['sha256']:
            raise ValueError('wrong PE '+dll)
        base=record['base']
        with pefile.PE(data=data) as image:
            if image.FILE_HEADER.Machine!=0x14c or base+record['size']>0x11000000:
                raise ValueError('unexpected module '+dll)
            table={e.name.decode():base+e.address for e in image.DIRECTORY_ENTRY_EXPORT.symbols
                   if e.name and not e.forwarder}
            unload,create=[table[key] for key in NAMES]
            iat,=[i.address-image.OPTIONAL_HEADER.ImageBase+base for desc in image.DIRECTORY_ENTRY_IMPORT
                  if desc.dll.lower()==b'msvcrt.dll' for i in desc.imports if i.name==b'wcscmp']
            if dll=='PCOM.dll':
                for api,rva in zip(PCOM,(0x4cd1,0x86ff,0x6411,0x63bc),strict=True):
                    if table[api]!=base+rva:raise ValueError('changed PCOM export '+api)
                    block(base+rva)
            image.relocate_image(base)
            mapped=image.get_memory_mapped_image()
            if len(mapped)>record['size']:
                raise ValueError('oversized PE '+dll)
            images[dll]=mapped
        count,=re.findall(r'CMP dword ptr \[(0x[0-9a-f]+)\],EAX',block(unload))
        names=[int(x,16) for x in re.findall(r'PUSH (0x[0-9a-f]+)',block(create))]
        module=names.pop()
        helper,=re.findall(r'CALL_FN\(([0-9a-f]+)\)',block(create))
        helper=int(helper,16)
        for pc in [helper]+[base+rva for rva in extra]:
            block(pc)
        if int(count,16)!=module+20 or not names or len(names)>4:
            raise ValueError('unexpected ATL layout '+dll)
        args=[base,len(mapped),unload,create,iat,module,helper,*names]
        entries.append('{"'+dll+'",'+','.join(hex(x) for x in args)+'}')
    crt=(project/'tools/vendor/recomp-kit/runtime/crt_strings.cpp').read_text()
    if crt!=(ROOT/'vendor/recomp-kit/runtime/crt_strings.cpp').read_text() or 'CRT("wcscmp", compare<2>)' not in crt:
        raise ValueError('CRT comparator mismatch')
    compare=crt[crt.index('template <unsigned U> uint32_t at'):crt.index('template <unsigned U> void put')]
    compare+=crt[crt.index('template <unsigned U, bool Fold = false, bool Limited = false> void compare'):]
    compare=compare[:compare.index('\ntemplate <unsigned U, bool Limited = false> void copy')]
    generated='\n'.join(blocks.values())+'\nstatic const Module modules[]={'+',\n'.join(entries)+'};\n'
    generated+='static const Block blocks[]={'+','.join(f'{{0x{pc:x},fn_{pc:08x}}}' for pc in blocks)+'};\n'
    return images,(compare+'\n'+generated).encode()


def run(project):
    images,generated=extract(project)
    return run_fixture(project,images,generated,'maple_exports',EXTRA,
                       ('classes','comparisons','queries','instructions'))


def run_fixture(project,images,generated,name,labels,fields,sources=()):
    kit=project/'tools/vendor/recomp-kit/runtime'
    driver=ROOT/'tests'/(name+'.cpp')
    inputs=[driver,*sources,Path(__file__),project/'runtime/startup.hpp',kit/'imports.h',kit/'guest.h',kit/'x86.h']
    report={'images':{k:hashlib.sha256(v).hexdigest() for k,v in images.items()},
            'code':hashlib.sha256(generated).hexdigest(),
            'test':hashlib.sha256(b'\0'.join(p.read_bytes() for p in inputs)).hexdigest()}
    with TemporaryDirectory(prefix=name+'-') as tmp:
        folder=Path(tmp)
        (folder/'guest.inc').write_bytes(generated)
        with (folder/'images.bin').open('wb') as f:
            for data in images.values():f.write(data)
        env=dict(os.environ,TMPDIR=tmp,EMCC_CORES='1',BINARYEN_CORES='1')
        def check(*args):
            return subprocess.check_output(args,cwd=folder,env=env,timeout=90)
        flags=['-std=c++20','-UNDEBUG','-I',project/'runtime','-I',kit,'-iquote',folder,driver]
        check('c++',*flags,'-o','native')
        native=check('./native')
        check('em++',*flags,'-sALLOW_MEMORY_GROWTH','-sNODERAWFS','-sENVIRONMENT=node','-o','guest.js')
        wasm=check('node','guest.js')
        if native!=wasm or len(native.splitlines())!=len(labels):
            raise ValueError('divergent guest exports')
        report['results']={}
        for dll,line in zip(labels,native.decode().splitlines(),strict=True):
            label,*values=line.split()
            if label!=dll or len(values)!=len(fields):raise ValueError('unexpected export summary')
            report['results'][dll]=dict(zip(fields,map(int,values)))
    return report


PCOM_SCOPE={
    'PcCreateObject':'Failure only. Uninitialized module or null output.',
    'PcSerializeObject':'Failure only. Uninitialized module and null object or archive.',
    'PcSerializeString':'Failure only. Missing string or archive.',
    'PcRootNameSpace':'Set, replace with same object, retrieve and clear using simulated AddRef and Release.',
}
MODULES={dll.lower() for dll in EXTRA}


def attach(rows,report):
    if set(report['images'])!=set(EXTRA) or set(report['results'])!=set(EXTRA):
        raise ValueError('incomplete Maple export modules')
    expected={(dll,api) for dll in MODULES for api in NAMES}
    expected.update(('pcom.dll',api) for api in PCOM)
    for dll,result in report['results'].items():
        if (any(type(result[k]) is not int or result[k]<=0 for k in ('classes','comparisons','queries','instructions'))
                or result['classes']>4 or result['queries']<2*result['classes']
                or result['queries']%2 or result['comparisons']<result['queries']):
            raise ValueError('invalid class evidence '+dll)
    for row in rows:
        dll,api=row['dll'],row['api']
        if row['project']!='ReMaple' or not (dll in MODULES and api in NAMES or dll=='pcom.dll' and api in PCOM):
            continue
        if ((dll,api) not in expected or row.get('guest_export')!='guest export '+dll+'!'+api
                or row.get('calls') or not row.get('resolved') or row.get('status') in ('stub','conflict')
                or any(row.get(k) for k in ('project_bindings','candidate','duplicate','implementation','isolated','abi_only'))):
            raise ValueError('invalid guest COM export '+dll+'!'+api)
        expected.remove((dll,api))
        if api in PCOM:
            _,owner,pc,n,_=PCOM[api]
            if (row.get('convention')!='cdecl' or row.get('words') is not None or
                    not row.get('declaration','').endswith('plain RET, arity unverified')):
                raise ValueError('unexpected PCOM declaration '+api)
            row.update(words=n,argument_bits=[32]*n,returns='HRESULT',error='failed HRESULT',
                       declaration=f'i386 {owner} slot at {pc:#x}, caller cleanup cdecl/{n} and translated plain RET')
            scope=PCOM_SCOPE[api]
        else:
            n=3 if api=='DllGetClassObject' else 0
            if (row.get('convention')!='stdcall' or row.get('words')!=n or row.get('argument_bits')!=[32]*n
                    or row.get('returns')!='HRESULT' or row.get('declaration')!='MinGW combaseapi.h STDAPI'):
                raise ValueError('unexpected DLL class ABI '+api)
            scope=('UTF-16 class names, GUID mismatch, null output and cached synthetic factory QueryInterface.'
                   if n else 'Zero, one and two module locks. Empty caches, simulated clock and processor count.')
        callback=api in ('DllGetClassObject','PcRootNameSpace')
        row.update(isolated='maple_exports.cpp',scope=scope,thread='guest',browser='none',
                   blocking=None if callback else False)
    if expected:raise ValueError('missing guest COM entries '+str(sorted(expected)))
