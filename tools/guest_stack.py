"""Pinned guest export stack observations. No host shim coverage is implied."""
import hashlib
import json
import struct
import subprocess
import sys

BF={'BF2Audio.dll':['getSoundEngine'],'RendDX9.dll':['initDll']}
# Exact instructions before direct IAT calls in the pinned client. Each
# group starts with a push for one stack slot, including scratch pushes
# overwritten by fstp in set_volume. Slots do not prove C argument types.
MILES={
    '_AIL_quick_play@8':['6a01 ff762003c8894e04'],
    '_AIL_quick_shutdown@0':[],  # no direct caller
    '_AIL_set_redist_directory@4':['6838dbaf00'],
    '_AIL_quick_startup@20':['6a01 6a08 6844ac0000 6a01 6a01'],
    '_AIL_quick_status@4':['ff7620'],
    '_AIL_quick_ms_position@4':['ff7620'],
    '_AIL_quick_set_ms_position@8':['57 ff7620'],
    '_AIL_quick_unload@4':['ff7620','50'],
    '_AIL_quick_load_mem@8':['50 ff75f0'],
    '_AIL_quick_halt@4':['50'],
    '_AIL_quick_set_volume@12':['51d9eed91c24d9442408 51d91c24 50'],
    '_AIL_quick_ms_length@4':['5069ffe8030000','ff76208bd02bd789550c'],
}
MAPLE={
    'mss32.dll':list(MILES),
    'ijl15.dll':['ijlFree','ijlInit','ijlRead','ijlWrite'],
    'MapleStory.exe':['ZtlTaskMemAllocImp','ZtlTaskMemFreeImp','ZtlTaskMemReallocImp'],
    'nmcogame.dll':['NMCO_'+n for n in ('CallNMFunc','MemoryFree','SetLocale','SetLocaleAndRegion',
        'SetPatchOption','SetUseFriendModuleOption','SetUseNGMOption','SetVersionFileUrlA')],
    'nmconew.dll':['NMCO_CallNMFunc','NMCO_MemoryFree'],
    'PCOM.dll':['PcCreateObject','PcFreeUnusedLibraries','PcInitModule','PcRootNameSpace',
                'PcSerializeObject','PcSerializeString','PcTermModule'],
    'WzFlashRenderer.dll':['InitializeFlashbyDevice','IsRenderFlash','LoadMediaFile','ReleaseFlash','RenderFlash'],
}


def caller_words(code,address):
    sites=code.split(b'\xff\x15'+struct.pack('<I',address))[1:]
    widths=set()
    for tail in sites:
        if tail.startswith(b'\x83\xc4\x10'):
            widths.add(4)
        elif tail.startswith(b'\x59\x59\xc2\x08\x00'):
            widths.add(2)
        elif tail.startswith(b'\x59') and tail[1:2]!=b'\x59':
            widths.add(1)
        else:
            raise ValueError('unexpected caller cleanup')
    if len(widths)!=1:
        raise ValueError('ambiguous or missing caller cleanup')
    return widths.pop()


def miles_sites(code,address,api):
    prefixes=code.split(b'\xff\x15'+struct.pack('<I',address))[:-1]
    patterns=MILES[api]
    if len(prefixes)!=len(patterns):
        raise ValueError('unexpected Miles caller count '+api)
    for prefix,pattern in zip(prefixes,patterns):
        if len(pattern.split())*4!=int(api.split('@')[1]) or not prefix.endswith(bytes.fromhex(pattern)):
            raise ValueError('unexpected Miles stack setup '+api)
    return len(prefixes)


def collect(bf,maple):
    import pefile
    base=maple/'tools/bin/s3'
    files=json.loads((bf/'profiles/bf2-150/inputs.lock.json').read_text())['files']
    images=json.loads((base/'dll-inputs-media.json').read_text())
    images['MapleStory.exe']={'sha256':json.loads((maple/'runtime/v083/boot-seeds.json').read_text())['image_sha256']}
    request={name:dict(names=names,sha256=files[name]) for name,names in BF.items()}
    for name,names in MAPLE.items():
        request[name]=dict(names=names,sha256=images[name]['sha256'],path=str((base/'client'/name).resolve()))
    result=json.loads(subprocess.check_output([sys.executable,'-B','tests/pe_returns.py'],cwd=bf,
                                              input=json.dumps(request),text=True))
    if set(result)!={name.lower()+'!'+api for name,r in request.items() for api in r['names']}:
        raise ValueError('incomplete guest stack report')
    data=(base/'client/MapleStory.exe').read_bytes()
    if hashlib.sha256(data).hexdigest()!=images['MapleStory.exe']['sha256']:
        raise ValueError('unexpected caller image')
    with pefile.PE(data=data,fast_load=True) as image:
        image.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_IMPORT']])
        code=b'\xcc'*16
        code=code.join(s.get_data() for s in image.sections if s.IMAGE_SCN_MEM_EXECUTE)
        lib,=[lib for lib in image.DIRECTORY_ENTRY_IMPORT if lib.dll.lower()==b'nmcogame.dll']
        for entry in lib.imports:
            key='nmcogame.dll!'+entry.name.decode()
            result[key]['caller_words']=caller_words(code,entry.address)
        lib,=[lib for lib in image.DIRECTORY_ENTRY_IMPORT if lib.dll.lower()==b'mss32.dll']
        if sorted(e.name.decode() for e in lib.imports)!=sorted(MILES):
            raise ValueError('unexpected Miles imports')
        for entry in lib.imports:
            api=entry.name.decode()
            result['mss32.dll!'+api]['sites']=miles_sites(code,entry.address,api)
    return result


def attach(row,record):
    dll,api=row['dll'],row['api']
    if dll=='mss32.dll':
        if (api not in MILES or row['project']!='ReMaple' or not row.get('guest_export')
                or row.get('calls') or row.get('convention')!='stdcall'
                or record['pop']!=int(api.split('@')[1]) or record['pop']!=4*row['words']
                or record['sites']!=len(MILES[api])):
            raise ValueError('unexpected Miles binding '+api)
        row['declaration']='i386 export suffix + '+('callee cleanup + IAT stack setup' if record['sites']
                                                    else 'plain RET, no direct IAT caller')
        return
    if row.get('convention') or row.get('calls') or not row.get('guest_export'):
        raise ValueError('unexpected guest binding '+api)
    pop,reads,entry=record['pop'],record['ebp_reads'],record['entry']
    words=None
    if dll in ('ijl15.dll','maplestory.exe'):
        if not pop or pop%4:
            raise ValueError('expected callee cleanup '+api)
        words=pop//4
        if entry.startswith('558bec'):
            if reads!=list(range(8,8+pop,4)):
                raise ValueError('callee frame mismatch '+api)
        elif words!=1 or not entry.startswith('ff742404'):
            raise ValueError('unexpected ESP argument '+api)
        convention='stdcall'
        source='stack reads + callee cleanup'
    elif pop:
        raise ValueError('unexpected callee cleanup '+api)
    elif dll=='nmcogame.dll':
        words=record['caller_words']
        convention='cdecl'
        source='IAT caller cleanup + plain RET'
    elif dll=='nmconew.dll':
        words={'NMCO_CallNMFunc':4,'NMCO_MemoryFree':1}[api]
        if reads!=list(range(8,8+4*words,4)) or not entry.startswith('558bec'):
            raise ValueError('unexpected NMCO callback frame')
        convention='cdecl'
        source='NMCO callback forwarding + frame reads + plain RET'
    elif reads and entry.startswith(('558bec','b8')):
        # PCOM's three serialization/factory wrappers enter via an SEH
        # prologue helper. A positive frame read establishes input, not arity.
        if not entry.startswith('558bec') and (dll!='pcom.dll' or entry[10:12]!='e8'):
            raise ValueError('unexpected SEH prologue '+api)
        if 8 not in reads:
            raise ValueError('missing first stack argument '+api)
        convention='cdecl'
        source='frame inputs + plain RET, arity unverified'
    elif api=='PcRootNameSpace' and entry.startswith('568b742408'):
        convention='cdecl'
        source='ESP input + plain RET, arity unverified'
    else:
        row['declaration']='i386 plain RET, no proven stack inputs, convention unresolved'
        return
    row.update(convention=convention,declaration='i386 '+source)
    if words is not None:
        row['words']=words


def annotate(rows,report):
    pending=set(report)
    for row in rows:
        key=row['dll']+'!'+row['api']
        if key in pending:
            attach(row,report[key])
            pending.remove(key)
    if pending:
        raise ValueError('missing guest exports '+str(pending))
