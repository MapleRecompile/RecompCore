"""Exercise the translated ZLZ filter constructors, close and object pools."""
import hashlib
import json
from pathlib import Path
from tools.maple_exports import block_reader,run_fixture

DLL='ZLZ.dll'
NAMES={
    '?ZLZCreateDeflator@@YAPAUZIStream@@HPAU1@H@Z':'deflator',
    '?ZLZCreateInflator@@YAPAUZIStream@@HPAU1@I@Z':'inflator',
    '?ZLZCloseFilter@@YAXPAUZIStream@@@Z':'close_filter',
}


def run(project):
    import pefile
    root=project/'tools/bin/s3'
    meta=json.loads((root/'dll-inputs-media.json').read_text())[DLL]
    data=(root/'client'/DLL).read_bytes()
    base=meta['base']
    if base!=0x10200000 or hashlib.sha256(data).hexdigest()!=meta['sha256']:
        raise ValueError('unexpected ZLZ image')
    blocks,block=block_reader(project)
    with pefile.PE(data=data) as pe:
        if pe.FILE_HEADER.Machine!=0x14c:raise ValueError('expected i386')
        table={e.name.decode():base+e.address for e in pe.DIRECTORY_ENTRY_EXPORT.symbols
               if e.name and not e.forwarder}
        pe.relocate_image(base)
        mapped=pe.get_memory_mapped_image()
    if len(mapped)>min(meta['size'],0x20000):raise ValueError('oversized ZLZ module')
    generated=f'constexpr U image_size={len(mapped)};\n'
    for api,name in NAMES.items():
        block(table[api])
        generated+=f'constexpr U {name}={table[api]};\n'
    for offset in (0x4110,0x40e0,0x8f40,0xb870,0x4340,0x7590,0xc270,0xb350,0xb370,
                   0xb770,0xb790,0x3f60,0xb950,0xb980,0xbb00):
        block(base+offset)
    generated+='\n'.join(blocks.values())
    generated+='\nstatic const Block blocks[]={'+','.join(f'{{0x{pc:x},fn_{pc:08x}}}' for pc in blocks)+'};\n'
    return run_fixture(project,{DLL:mapped},generated.encode(),'maple_filters',NAMES.values(),
                       ('calls','instructions'),[Path(__file__)])


CASES={
    'deflator':(10,'Default and clamped levels, two output limits and pooled buffer reuse.'),
    'inflator':(8,'Zero, one, 65536 and maximum limits in both modes.'),
    'close_filter':(18,'Both virtual destructors, end calls, locks, buffer and filter recycling.'),
}


def attach(rows,report):
    if set(report['images'])!={DLL} or set(report['results'])!=set(CASES):
        raise ValueError('incomplete ZLZ evidence')
    pending=set(NAMES)
    for row in rows:
        key=row['api']
        if row['project']!='ReMaple' or row['dll']!=DLL.lower():continue
        if (key not in pending or row.get('guest_export')!='guest export '+DLL.lower()+'!'+key
                or row.get('owners')!=['Canvas.dll'] or row.get('status') in ('stub','conflict')
                or any(row.get(k) for k in ('resolved','calls','absent','project_bindings','candidate',
                                            'duplicate','implementation','isolated','abi_only'))):
            raise ValueError('unexpected ZLZ binding '+key)
        pending.remove(key)
        name=NAMES[key]
        count,scope=CASES[name]
        words=1 if name=='close_filter' else 3
        if (row.get('declaration')!=f'llvm-undname i686 cdecl/{words}' or row.get('words')!=words
                or row.get('convention')!='cdecl' or row.get('argument_bits')!=[32]*words
                or row.get('returns')!=('void' if words==1 else 'struct ZIStream *')):
            raise ValueError('unexpected ZLZ stack '+key)
        result=report['results'][name]
        if result['calls']!=count or type(result['instructions']) is not int or result['instructions']<=count:
            raise ValueError('insufficient ZLZ execution '+key)
        row.update(isolated='maple_filters.cpp',scope=scope+' Single thread, prefilled pools, simulated zlib init/end.',
                   error='no separate error observed' if words==1 else 'NULL',thread='guest',browser='none',
                   blocking=True)
    if pending:raise ValueError('missing ZLZ exports '+str(sorted(pending)))
