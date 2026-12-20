"""Run the translated Miles Quick exports in an isolated guest address space."""
import hashlib
import json
from pathlib import Path

from tools.guest_stack import MILES
from tools.maple_exports import block_reader, run_fixture

DLL='mss32.dll'
# The C++ fixture uses these names as constants, independent of export order.
def symbol(api):
    return api.removeprefix('_AIL_').split('@')[0]


def run(project):
    import pefile
    root=project/'tools/bin/s3'
    meta=json.loads((root/'dll-inputs-media.json').read_text())[DLL]
    data=(root/'client'/DLL).read_bytes()
    base=meta['base']
    if base!=0xf00000 or hashlib.sha256(data).hexdigest()!=meta['sha256']:
        raise ValueError('unexpected Miles image')
    blocks,block=block_reader(project)
    with pefile.PE(data=data) as pe:
        if pe.FILE_HEADER.Machine!=0x14c:raise ValueError('expected i386')
        table={e.name.decode():base+e.address for e in pe.DIRECTORY_ENTRY_EXPORT.symbols
               if e.name and not e.forwarder}
        pe.relocate_image(base)
        mapped=pe.get_memory_mapped_image()
    if len(mapped)>meta['size'] or len(mapped)>0x100000:raise ValueError('oversized Miles module')
    generated=f'static constexpr U image_size={len(mapped)};\n'
    for api in MILES:
        block(table[api])
        generated+=f'static constexpr U {symbol(api)}={table[api]};\n'
    for offset in (0x4a10,0x4b70,0x4f60,0x5060,0x53d0,0x5530,0x56b0,0x5710,0x5790,0x1090,0x12c50,0x12bb0,0x38950,0x4c70):
        block(base+offset)
    generated+='\n'.join(blocks.values())
    generated+='\nstatic const Block blocks[]={'+','.join(f'{{0x{pc:x},fn_{pc:08x}}}' for pc in blocks)+'};\n'
    return run_fixture(project,{DLL:mapped},generated.encode(),'maple_miles',
                       [symbol(k) for k in MILES],('calls','instructions'),[Path(__file__)])


SCOPES={
    'quick_halt':(3,'void','Null, unsupported type and live voice teardown.'),
    'quick_load_mem':(4,'pointer','Null, allocator failure and borrowed buffer with simulated type detection.'),
    'quick_ms_length':(3,'U32','Null, unsupported type and simulated playing length.'),
    'quick_ms_position':(5,'U32','Null, cached positions and simulated playing position.'),
    'quick_play':(4,'S32','Null, unsupported type and one loop with a simulated sample driver.'),
    'quick_set_ms_position':(5,'void','Null, cached 32-bit offsets and active driver seek.'),
    'quick_set_volume':(3,'void','Null, cached and active float volume and pan.'),
    'quick_shutdown':(2,'void','Idle and active shutdown with automatic unload and driver close.'),
    'quick_startup':(4,'S32','Disabled, driver failure, digital only and repeated startup.'),
    'quick_status':(7,'S32','Null, stored states and transitions from loaded to playing.'),
    'quick_unload':(2,'void','Null and list removal with caller-owned buffer and simulated allocator.'),
    'set_redist_directory':(6,'pointer','Null, dot, empty, slash, colon and implicit slash. Short ASCII only.'),
}


def attach(rows,report):
    if set(report['images'])!={DLL} or set(report['results'])!=set(SCOPES):
        raise ValueError('incomplete Miles evidence')
    pending=set(MILES)
    for row in rows:
        if row['project']!='ReMaple' or row['dll']!=DLL:continue
        api=row['api']
        if (api not in pending or row.get('guest_export')!='guest export '+DLL+'!'+api
                or row['owners']!=['MapleStory.exe'] or row.get('status') in ('stub','conflict')
                or any(row.get(k) for k in ('calls','resolved','absent','project_bindings','candidate',
                                            'duplicate','implementation','isolated','abi_only'))):
            raise ValueError('unexpected Miles export '+api)
        pending.remove(api)
        words=int(api.split('@')[1])//4
        declaration='i386 export suffix + '+('callee cleanup + IAT stack setup' if MILES[api]
                                              else 'plain RET, no direct IAT caller')
        if row.get('convention')!='stdcall' or row.get('words')!=words or row.get('declaration')!=declaration:
            raise ValueError('unexpected Miles stack '+api)
        count,returns,scope=SCOPES[symbol(api)]
        result=report['results'][symbol(api)]
        if result['calls']!=count or type(result['instructions']) is not int or result['instructions']<=count:
            raise ValueError('insufficient Miles execution '+api)
        error='zero' if symbol(api) in ('quick_play','quick_startup','quick_load_mem') else 'no separate error observed'
        row.update(isolated='maple_miles.cpp',scope=scope+' Isolated guest, simulated backend, no PCM verification.',
                   argument_bits=[32]*words,returns=returns,error=error,thread='guest',browser='none',blocking=False)
    if pending:raise ValueError('missing Miles exports '+str(sorted(pending)))
