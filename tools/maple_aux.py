"""Run NMCO configuration and IJL state management without host services."""
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from tools.maple_exports import block_reader,run_fixture

NM='nmcogame.dll'
NEW='nmconew.dll'
DISPATCH='NMCO_CallNMFunc'
RELEASE='NMCO_MemoryFree'
IJ='ijl15.dll'
CONFIG={
    NM:(0xfa0000,('NMCO_CallNMFunc','NMCO_MemoryFree','NMCO_SetLocale','NMCO_SetLocaleAndRegion',
                  'NMCO_SetPatchOption','NMCO_SetUseFriendModuleOption','NMCO_SetUseNGMOption',
                  'NMCO_SetVersionFileUrlA')),
    IJ:(0xea0000,('ijlInit','ijlFree','ijlRead','ijlWrite')),
}
HELPERS=(0xfb1c30,0xfb18b0,0xfb1a50,0xfb1c60,0xfb1b70,0xfa1000,0xfa6a00,0xfa6870,0xfa6500,0xfa6510,0xfa6820,0xfa6d30,
         0xfa6a30,0xfa1310,0xfa78e0,0xfc81e4,0xec8970,0xec7aa0,0xec7de0,0xec94a0,0xec8a40,0xec7d10,0xec7db0,0xee674f,0xee675d)
IMPORTS={0xfd8034:'MultiByteToWideChar',0xfd8038:'lstrlenA',0xfd8098:'InterlockedDecrement',
         0xfd80c8:'GetCurrentThreadId',0xfd80cc:'InterlockedCompareExchange'}


def run(project):
    import pefile
    root=project/'tools/bin/s3'
    meta=json.loads((root/'dll-inputs-media.json').read_text())
    blocks,block=block_reader(project)
    images={}
    entries=[]
    release=Path(__file__).resolve().parents[1]/'tests/maple_release.py'
    roots,generated=json.loads(subprocess.check_output([sys.executable,'-B',release],cwd=project,timeout=30))
    generated+='\n'

    for dll,(base,names) in {**CONFIG,NEW:(0x10400000,(DISPATCH,RELEASE))}.items():
        data=(root/'client'/dll).read_bytes()
        if base!=meta[dll]['base'] or hashlib.sha256(data).hexdigest()!=meta[dll]['sha256']:
            raise ValueError('unexpected module '+dll)
        with pefile.PE(data=data) as pe:
            if pe.FILE_HEADER.Machine!=0x14c:raise ValueError('expected i386')
            if dll in (NM,NEW):
                imports={i.address-pe.OPTIONAL_HEADER.ImageBase+base:i.name.decode()
                         for d in pe.DIRECTORY_ENTRY_IMPORT for i in d.imports if i.name}
                expected=IMPORTS if dll==NM else {0x10542178:'HeapFree',0x1054217c:'GetProcessHeap'}
                if not expected.items()<=imports.items():raise ValueError('unexpected NMCO imports')
            elif dll==IJ and (pe.get_data(0x27930,1)!=b'\xc3' or pe.get_data(0x27c80,15).hex()!='578b7c24088b4c240c33c0f3aa5fc3'):
                raise ValueError('unexpected IJL zero fill')
            table={e.name.decode():base+e.address for e in pe.DIRECTORY_ENTRY_EXPORT.symbols
                   if e.name and not e.forwarder}
            pe.relocate_image(base)
            images[dll]=pe.get_memory_mapped_image()
        if len(images[dll])>min(0x350000 if dll==NEW else 0x60000,meta[dll]['size']):raise ValueError('oversized '+dll)
        generated+=f'constexpr U size_{dll.split(".")[0]}={len(images[dll])};\n'
        for name in names:
            pc=table[name]
            if dll==NEW and name==RELEASE:
                if pc!=0x1049f600 or pc not in roots:raise ValueError('unexpected release export')
            else:block(pc)
            label={DISPATCH:'NewDispatch',RELEASE:'NewRelease'}[name] if dll==NEW else name
            entries.append(label)
            generated+=f'constexpr U {label}={pc};\n'
    for pc in HELPERS+(0x1049f400,0x10405200,0x104bd2e0,0x104bd2f0,0x104bd410,0x104be3d0,
                       0x104c10a0,0x104c10c0,0x10405010,0x104c36a0):block(pc)
    generated+='\n'.join(blocks.values())
    generated+='\nstatic const Block blocks[]={'+','.join(f'{{0x{pc:x},fn_{pc:08x}}}' for pc in [*roots,*blocks])+'};\n'
    return run_fixture(project,images,generated.encode(),'maple_aux',entries,('calls','instructions'),[Path(__file__),release])


# stack words, calls, result, isolated behavior
CASES={
    'NMCO_CallNMFunc':(4,3,'U32','Four forwarded words and three callback results.'),
    'NMCO_MemoryFree':(1,2,'void','No hook and simulated free hook with pointer forwarding.'),
    'NMCO_SetLocale':(1,3,'U32','Rejected and accepted locale, reset hooks and retry count.'),
    'NMCO_SetLocaleAndRegion':(2,3,'U32','Rejected and accepted locale and region pairs.'),
    'NMCO_SetPatchOption':(1,3,'U32','Patch option stored verbatim.'),
    'NMCO_SetUseFriendModuleOption':(1,3,'U32','Friend module option stored verbatim.'),
    'NMCO_SetUseNGMOption':(1,3,'U32','NGM option stored verbatim.'),
    'NMCO_SetVersionFileUrlA':(1,2,'U32','ASCII conversion up to 127 bytes with absent locale. No URL persistence.'),
    'ijlInit':(1,3,'S32','Defaults and both allocation failures. Second failure requires ijlFree.'),
    'ijlFree':(1,2,'S32','Release after partial or successful initialization.'),
    'ijlRead':(2,2,'S32','Empty input with -1 and 4096 modes returns -8.'),
    'ijlWrite':(2,2,'S32','Empty output with -1 and 4096 modes returns -8.'),
}
CALLBACKS={'NMCO_CallNMFunc':'NMCO dispatch','NMCO_MemoryFree':'NMCO release'}


def attach(rows,report):
    if set(report['images'])!=set(CONFIG)|{NEW} or set(report['results'])!=set(CASES)|{'NewDispatch','NewRelease'}:
        raise ValueError('incomplete auxiliary evidence')
    pending={(dll,key) for dll,(_,names) in CONFIG.items() for key in names}
    for row in rows:
        dll,key=row['dll'],row['api']
        if row['project']!='ReMaple' or dll not in CONFIG:continue
        if ((dll,key) not in pending or row.get('guest_export')!='guest export '+dll+'!'+key
                or row.get('owners')!=['MapleStory.exe'] or row.get('status') in ('stub','conflict')
                or any(row.get(k) for k in ('calls','resolved','absent','project_bindings','candidate',
                                            'duplicate','implementation','isolated','abi_only'))):
            raise ValueError('unexpected auxiliary export '+key)
        pending.remove((dll,key))
        words,count,returns,scope=CASES[key]
        convention,decl=('cdecl','i386 IAT caller cleanup + plain RET') if dll==NM else (
                         'stdcall','i386 stack reads + callee cleanup')
        if row.get('convention')!=convention or row.get('words')!=words or row.get('declaration')!=decl:
            raise ValueError('unexpected stack '+key)
        result=report['results'][key]
        if result['calls']!=count or type(result['instructions']) is not int or result['instructions']<=count:
            raise ValueError('insufficient execution '+key)
        scope+=(' Single thread, simulated lock primitives and local tables.' if dll==NM else
                ' Simulated allocator and CPU dispatch. No pixel conversion.')
        error=('negative IJL status' if dll==IJ else 'zero' if key.startswith('NMCO_SetLocale')
               else 'callback result' if key=='NMCO_CallNMFunc' else 'no separate error observed')
        row.update(isolated='maple_aux.cpp',scope=scope,argument_bits=[32]*words,returns=returns,
                   error=error,thread='guest',browser='none',blocking=None if key in CALLBACKS else dll==NM)
    if pending:raise ValueError('missing auxiliary exports '+str(sorted(pending)))


DYNAMIC={
    DISPATCH:('NewDispatch',4,1,'U32','zero for missing handler',
              'Translated nmcogame callback into nmconew. Simulated lock and null handler lookup only.'),
    RELEASE:('NewRelease',1,9,'void','no separate error observed',
             'Fresh translation from boot seeds. Preinitialized manager, simulated locks, memmove and heap. '
             'Null, unknown, repeated and tracked pointers. No live scene call.'),
}


def attach_dispatch(rows,report):
    for api,(label,words,count,returns,error,scope) in DYNAMIC.items():
        matches=[r for r in rows if (r['project'],r['dll'],r['api'])==('ReMaple',NEW,api)]
        if len(matches)!=1:raise ValueError('missing or duplicate NMCO export '+api)
        row=matches[0]
        result=report['results'][label]
        if (row.get('guest_export')!='guest export '+NEW+'!'+api or row.get('status') in ('stub','conflict')
                or row.get('convention')!='cdecl' or row.get('words')!=words
                or row.get('declaration')!='i386 NMCO callback forwarding + frame reads + plain RET'
                or not row.get('resolved') or any(row.get(k) for k in ('calls','owners','absent','project_bindings',
                    'candidate','duplicate','implementation','isolated','abi_only'))
                or result['calls']!=count or type(result['instructions']) is not int or result['instructions']<=count):
            raise ValueError('unexpected NMCO export evidence '+api)
        row.update(isolated='maple_aux.cpp',argument_bits=[32]*words,returns=returns,error=error,
                   thread='guest',browser='none',blocking=True,scope=scope)
