"""Pinned guest export stack observations. No host shim coverage is implied."""
import hashlib
import json
import struct
import subprocess
import sys

BF={'BF2Audio.dll':['getSoundEngine'],'RendDX9.dll':['initDll']}
MAPLE={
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
    return result


def attach(row,record):
    dll,api=row['dll'],row['api']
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
