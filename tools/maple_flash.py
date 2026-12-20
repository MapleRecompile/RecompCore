"""Execute translated renderer control flow against synthetic movie objects."""
import hashlib
import json
from pathlib import Path
import struct

from tools.maple_exports import block_reader,run_fixture

DLL='WzFlashRenderer.dll'
CALLER='Gr2D_DX8.dll'
# In GetProcAddress slot order. Bind the slots to consumer instructions,
# including caller cleanup. IsRenderFlash is a leaf reading a single byte.
SLOTS={
    'InitializeFlashbyDevice':(1,0x7b1c,'8d450850ff560485c059'),
    'LoadMediaFile':(1,0x7c2c,'8b7f083bfb741356ffd783f80159'),
    'RenderFlash':(3,0x7cb1,'8b410c8365fc0085c05356578965f074328b511cffb2280300008b5134d1ea2b512403512c528b5130d1ea2b512003512852ffd083c40c'),
    'ReleaseFlash':(0,0x7b67,'7403ff5610ff36'),
    'IsRenderFlash':(0,None,None),
}


def check_slots(image,base):
    for i,(name,(_,offset,code)) in enumerate(SLOTS.items(),1):
        pos=0x7b94+16*(i-1)
        addr=struct.unpack_from('<I',image,pos)[0]-base
        if (image[pos-1]!=0x68 or addr<0 or not image.startswith(name.encode()+b'\0',addr)
                or image[pos+4:pos+13]!=bytes.fromhex('ff36ffd785c08946')+bytes([4*i])
                or offset and not image.startswith(bytes.fromhex(code),offset)):
            raise ValueError('unexpected renderer slot '+name)


def run(project):
    import pefile
    root=project/'tools/bin/s3'
    meta=json.loads((root/'dll-inputs-media.json').read_text())
    blocks,block=block_reader(project,'augment_10959372_')
    for dll in (CALLER,DLL):
        data=(root/'client'/dll).read_bytes()
        if hashlib.sha256(data).hexdigest()!=meta[dll]['sha256']:raise ValueError('unexpected '+dll)
        with pefile.PE(data=data) as pe:
            if pe.FILE_HEADER.Machine!=0x14c:raise ValueError('expected i386')
            if dll==CALLER:
                check_slots(pe.get_memory_mapped_image(),pe.OPTIONAL_HEADER.ImageBase)
                continue
            base=meta[dll]['base']
            table={e.name.decode():base+e.address for e in pe.DIRECTORY_ENTRY_EXPORT.symbols
                   if e.name and not e.forwarder}
            pe.relocate_image(base)
            mapped=pe.get_memory_mapped_image()
    if base!=0x10900000 or len(mapped)>min(0x100000,meta[DLL]['size']):raise ValueError('unexpected renderer layout')
    if mapped[0x1570:0x1578]!=bytes.fromhex('0fb605b3e09610c3') or table['IsRenderFlash']!=base+0x1570:
        raise ValueError('unexpected renderer status leaf')
    generated=f'constexpr U image_size={len(mapped)};\n'
    for name in SLOTS:
        block(table[name])
        generated+=f'constexpr U {name}={table[name]};\n'
    for pc in (0x109011f0,0x10901290,0x10926820,0x10926810,0x10931990,0x10933690,0x10926c20,0x10928da0):
        block(pc)
    generated+='\n'.join(blocks.values())
    generated+='\nstatic const Block blocks[]={'+','.join(f'{{0x{pc:x},fn_{pc:08x}}}' for pc in blocks)+'};\n'
    report=run_fixture(project,{DLL:mapped},generated.encode(),'maple_flash',SLOTS,('calls','instructions'),[Path(__file__)])
    report['caller']=meta[CALLER]['sha256']
    return report


SCOPES={
    'InitializeFlashbyDevice':(1,'Device indirection, hooks and renderer installation.'),
    'LoadMediaFile':(4,'Null, missing movie, missing view and successful metadata callback.'),
    'RenderFlash':(8,'Disabled, clipped, edge placement, tick threshold and last frame.'),
    'ReleaseFlash':(1,'Virtual release with zero flag.'),
    'IsRenderFlash':(3,'Read flag before rendering, during playback and after the final frame.'),
}
CALLBACKS={'ReleaseFlash':'renderer release','LoadMediaFile':'movie view','RenderFlash':'frame operations'}


def attach(rows,report):
    if set(report['images'])!={DLL} or set(report['results'])!=set(SLOTS) or not report.get('caller'):
        raise ValueError('incomplete renderer evidence')
    pending=set(SLOTS)
    for row in rows:
        key=row['api']
        if row['project']!='ReMaple' or row['dll']!=DLL.lower():continue
        if (key not in pending or row.get('guest_export')!='guest export '+DLL.lower()+'!'+key
                or not row.get('resolved') or row.get('status') in ('stub','conflict')
                or any(row.get(k) for k in ('owners','calls','absent','project_bindings','candidate',
                                            'duplicate','implementation','isolated','abi_only'))):
            raise ValueError('unexpected renderer binding '+key)
        pending.remove(key)
        words,offset,_=SLOTS[key]
        previous=('i386 frame inputs + plain RET, arity unverified' if words else
                  'i386 plain RET, no proven stack inputs, convention unresolved')
        if (row.get('declaration')!=previous or row.get('words') is not None or
                row.get('convention')!=('cdecl' if words else None)):
            raise ValueError('unexpected renderer stack '+key)
        count,scope=SCOPES[key]
        result=report['results'][key]
        if result['calls']!=count or type(result['instructions']) is not int or result['instructions']<=count:
            raise ValueError('insufficient renderer execution '+key)
        source=f'Gr2D_DX8.dll RVA {offset:#x}' if offset else 'byte load and plain RET'
        # cdecl/0 and stdcall/0 have identical stack effects here.
        abi=f'caller cleanup cdecl/{words}' if words else 'cdecl/0 equivalent, no stack arguments'
        row.update(isolated='maple_flash.cpp',scope=scope+' Synthetic movie objects, no SWF decoding or pixels.',
                   declaration=f'i386 {source}, {abi}',words=words,argument_bits=[32]*words,convention='cdecl',
                   returns='U32',error='one' if key=='LoadMediaFile' else 'no separate error observed',
                   thread='guest',browser='none',blocking=None if key in CALLBACKS else False)
    if pending:raise ValueError('missing renderer exports '+str(sorted(pending)))
