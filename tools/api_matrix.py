"""Inventory local imports. Optional JSONL events: project, dll, api, scene, count."""
import argparse
import collections
import hashlib
import json
from pathlib import Path
import re


def bf_imports(root):
    text = (root/'generated/client/src/initializers/modules.inc').read_text()
    owners = {i: name for name, i in re.findall(r'\{"([^"]+)", [^\n]*?imports_(\d+),', text)}
    for i, block in re.findall(r'Import imports_(\d+)\[\] = \{(.*?)\};', text, re.S):
        for dll, name, ordinal in re.findall(r'\{\d+, "([^"]+)", (?:"([^"]*)"|nullptr), (\d+)\}', block):
            yield owners[i], dll, name or '#'+ordinal


def maple_imports(root):
    import pefile
    base = root/'tools/bin/s3'
    images = json.loads((base/'dll-inputs-media.json').read_text())
    images['MapleStory.exe'] = {'sha256': json.loads((root/'runtime/v083/boot-seeds.json').read_text())['image_sha256']}
    for owner, meta in images.items():
        data = (base/'client'/owner).read_bytes()
        if hashlib.sha256(data).hexdigest() != meta['sha256']:
            raise ValueError(owner)
        pe = pefile.PE(data=data, fast_load=True)
        kinds = ['IMAGE_DIRECTORY_ENTRY_IMPORT', 'IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT']
        pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY[k] for k in kinds])
        for kind in kinds:
            for lib in getattr(pe, kind[6:], []):
                for item in lib.imports:
                    yield owner, lib.dll.decode(), item.name.decode() if item.name else '#'+str(item.ordinal)


def inventory(projects, events):
    rows = collections.defaultdict(lambda: dict(owners=set(), calls=collections.Counter(), resolved=collections.Counter(), absent=collections.Counter(), status='unverified'))
    for project, imports in projects.items():
        for owner, dll, api in imports:
            rows[project, dll.lower(), api]['owners'].add(owner)
    for event in events:
        project, count = event['project'], event['count']
        if project not in projects or type(count) is not int or count < 0 or not event['scene']:
            raise ValueError(event)
        field = 'calls'
        if 'found' in event:
            if type(event['found']) is not bool:
                raise ValueError(event)
            field = 'resolved' if event['found'] else 'absent'
        rows[project, event['dll'].lower(), event['api']][field][event['scene']] += count
    return [dict(row, project=p, dll=d, api=a, owners=sorted(row['owners']))
            for (p,d,a),row in sorted(rows.items())]


def maple_bindings(root):
    """Use the consumer inventory so project aliases never count as calls."""
    import subprocess
    import sys
    data = json.loads(subprocess.check_output([sys.executable,'-B','-c',
        'import boundaries,json;print(json.dumps(boundaries.inventory({})))'],
        cwd=root/'tools/s8'))
    result = collections.defaultdict(list)
    for entry in data['registrations']+data['aliases']:
        dll,api = entry['interface'].split('!',1)
        if re.fullmatch('ord[0-9]+',api):
            api = '#'+api[3:]
        key=dll.lower(),api
        if key in result:
            raise ValueError(('duplicate project registration',key))
        result[key].append(entry)
    for dll,api,handler,path in (
            ('msvcr80.dll','__recomp_crt_thread','thread_entry','tools/vendor/recomp-kit/runtime/crt_startup.cpp'),
            ('v083.dll','IntroPreload','load_intro','runtime/resources/lazy-wz.cpp')):
        registration=f'imports_alloc_trampoline("{dll}", "{api}", {handler}, 1)'
        if (root/path).read_text().count(registration)!=1:
            raise ValueError('unexpected thread trampoline '+api)
        if (dll,api) in result:
            raise ValueError(('duplicate trampoline',dll,api))
        result[dll,api].append(dict(source=path,handler=handler,arguments='1'))
    return result


def merge_signatures(row, signatures):
    conventions={cc for cc,_ in signatures if cc!='unknown'}
    widths={words for _,words in signatures if words is not None}
    if len(conventions)>1 or len(widths)>1:
        row['status']='conflict'
    elif conventions:
        row.update(convention=conventions.pop(),words=next(iter(widths),None))


RAW_NAME=('msvcrt.dll','?raw_name@type_info@@QBEPBDXZ')


def maple_callback_declarations(bindings,startup,crt,lazy):
    """Check the guest caller and adapter separately for internal thread entries."""
    result={}
    for dll in ('msvcr71.dll','msvcrt.dll'):
        key=dll,'__dllonexit'
        entries=bindings.get(key,[])
        if (len(entries)!=1 or entries[0].get('arguments')!='ARGC_CDECL'
                or entries[0].get('handler')!='register_dll_exit_callback'
                or entries[0].get('source')!='runtime/startup.cpp'):
            raise ValueError('unexpected CRT exit registration '+dll)
        body=startup.split('static void register_dll_exit_callback(X86 *c)\n{',1)[1].split('\n}',1)[0]
        if re.findall(r'\barg\(c, (\d+)\)',body)!=['0','1','2'] or 'set_eax(c, callback);' not in body:
            raise ValueError('unexpected CRT exit arguments')
        result[key]=('cdecl',3,'ReMaple exit handler cdecl/3')
    thread=crt.split('void thread_entry(X86 *c) {',1)[1].split('\n}',1)[0]
    begin=crt.split('void beginthread_(X86 *c) {',1)[1].split('\n}',1)[0]
    if ('size, trampoline, desc, Ex ? arg(c, 4)' not in begin
            or 'win32_call(c, "CreateThread", args, 6)' not in begin
            or re.findall(r'\barg\(c, (\d+)\)',thread)!=['0']
            or 'win32_call(c, "ExitThread", &code, 1)' not in thread):
        raise ValueError('unexpected CRT thread arguments')
    if ('const uint32_t args[]{0, 0, entry, 0, 0, 0};' not in lazy
            or 'intro_handle = guest_call(cpu, create, args, 6);' not in lazy
            or 'set_eax(cpu, 0);' not in lazy.split('void load_intro(X86 *cpu)',1)[1].split('\n}',1)[0]):
        raise ValueError('unexpected intro thread arguments')
    result['msvcr80.dll','__recomp_crt_thread']=('stdcall',1,'kit CreateThread trampoline stdcall/1')
    result['v083.dll','IntroPreload']=('stdcall',1,'ReMaple CreateThread trampoline stdcall/1')
    return result


def maple_stack_binding(key,entry,startup):
    # The registration counts popped stack words. A C++ receiver in ECX
    # does not appear in this count, even when it is the only input.
    if key[0] in ('msvcrt.dll','msvcr71.dll') and key[1]=='??1type_info@@UAE@XZ':
        if (entry['source']!='runtime/startup.cpp' or entry['handler']!='guest_crt::destroy_type'
                or entry['arguments']!='0' or startup.count('#include "guest_crt.hpp"')!=1):
            raise ValueError('unexpected type_info destructor')
        return 'thiscall',0
    if key==RAW_NAME:
        if (entry['source']!='runtime/startup.cpp' or entry['handler']!='raw_type_name'
                or entry['arguments']!='0' or startup.count('static void raw_type_name(X86 *c)')!=1):
            raise ValueError('unexpected type_info binding')
        body=startup.split('static void raw_type_name(X86 *c)',1)[1].split('\n}',1)[0]
        if ('const uint32_t descriptor = c->r[R_ECX];' not in body
                or 'set_eax(c, descriptor + 8);' not in body):
            raise ValueError('unexpected type_info receiver')
        return 'thiscall',0
    return 'stdcall',int(entry['arguments'])


def winmm_default(cmake):
    # Report fresh Wasm configurations only. Older binaries and cached OFF
    # builds retain the legacy table regardless of the source default.
    options=re.findall(r'^option\(V083_CORE_WINMM "[^"]+" (OFF|\$\{EMSCRIPTEN\})\)$',cmake,re.M)
    if len(options)!=1:
        raise ValueError('unknown WinMM build default')
    if options[0]=='OFF':
        return False
    rule="""if(V083_CORE_WINMM)
    set_property(SOURCE startup.cpp ../backends/audio/miles.cpp APPEND PROPERTY COMPILE_DEFINITIONS V083_CORE_WINMM=1)
endif()"""
    if cmake.count(rule)!=1:
        raise ValueError('unknown WinMM compilation scope')
    return True


def maple_winmm(row,bindings,*,enabled=False):
    # Retain the original kit width as provenance for the mixerOpen override.
    if (row['dll']!='winmm.dll' or len(bindings)!=1 or
            bindings[0].get('source')!='backends/audio/miles.cpp'):
        return
    entry=bindings[0]
    if row['api']=='mixerOpen':
        if (entry['arguments']=='5' and entry['handler']=='mixer_no_driver'
                and row.get('implementation')=='misc.cpp::m_mixerNoDriver'
                and row.get('words')==6 and row.get('convention')=='stdcall'):
            row.update(words=5,replaced_words=6)
    elif row.get('status')=='stub':
        if enabled:
            row['wasm_winmm']=True
        else:
            row['opt_in']='V083_CORE_WINMM'


def check_ordinal_bindings(bindings):
    from recompcore.registry import ORDINAL_NAMES
    for (dll,ordinal),name in ORDINAL_NAMES.items():
        if dll=='dsound.dll':
            continue
        entries=bindings.get((dll,ordinal),[])
        if dll=='oleaut32.dll':
            valid=len(entries)==1 and entries[0].get('alias_of')==dll+'!'+name
        else:
            named=bindings.get((dll,name),[])
            valid=(len(entries)==len(named)==1 and all(entries[0].get(k) and entries[0][k]==named[0].get(k)
                   for k in ('source','handler','arguments')))
        if not valid:
            raise ValueError('ordinal binding mismatch '+dll+'!'+ordinal)


def automation_bindings(kit,generated,source,startup):
    dll='oleaut32.dll'
    original={key:value for key,value in kit.items() if key[0]==dll}
    widths=dict(SysAllocString=1,SafeArrayDestroy=1,CreateErrorInfo=1,SetErrorInfo=2)
    added={(dll,n) for n in widths}
    if set(generated)!=original.keys()|added or any(generated[k]!=v for k,v in original.items()):
        raise ValueError('changed generated OLE table')
    for key in added:
        entry=generated[key]
        name=key[1]
        if (entry.words!=widths[name] or entry.convention!='stdcall' or entry.implementation!='oleaut32.cpp::o_'+name
                or source.count('void o_'+name+'(X86 *c) {')!=1
                or 'api == "'+name+'"' not in startup):
            raise ValueError('invalid generated OLE binding '+name)
    for key in sorted(added):
        kit.register(*key,generated[key])


def bind_automation(kit,project,startup):
    import subprocess
    import tempfile
    from recompcore.registry import kit_registry
    with tempfile.TemporaryDirectory(prefix='core-ole-table-') as folder:
        root=Path(folder)
        subprocess.run(['cmake','-DPOP_ROOT='+str((project/'tools/vendor/recomp-kit').resolve()),
                        '-P',(project/'runtime/resources/automation.cmake').resolve()],cwd=root,check=True)
        path=root/'generated/oleaut32.cpp'
        source=path.read_text()
        shared=(Path(__file__).resolve().parents[1]/'runtime/error-info.inc').read_text()
        if (source.count(shared)!=1 or source.count('sched_set_thread_exit_observer(error_info::detach);')!=1
                or 'api.starts_with("ErrorInfo_")' not in startup or 'api == "GetErrorInfo"' not in startup):
            raise ValueError('inconsistent error info integration')
        automation_bindings(kit,kit_registry(path.parent),source,startup)


def enrich(rows, bf, maple):
    import sys
    from dataclasses import asdict
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    from recompcore.registry import bind_dx_shims, kit_registry, bf_contracts, startup_contracts, annotate, annotate_declaration
    kit = kit_registry(root/'vendor/recomp-kit/runtime')
    for file in ('runtime/imports.cpp','runtime/misc.cpp','dx/dx.cpp','dx/dinput.cpp','dx/waveout.cpp',
                 'dx/d3d8.cpp','dx/dsound.cpp','dx/com.cpp','runtime/crt_math.cpp','runtime/crt_startup.cpp',
                 'runtime/seh.cpp','runtime/msvc_eh.cpp'):
        if ((root/'vendor/recomp-kit'/file).read_bytes()!=
                (maple/'tools/vendor/recomp-kit'/file).read_bytes()):
            raise ValueError('device registry source differs '+file)
    startup=(maple/'runtime/startup.cpp').read_text()
    if 'dx_register_shims();' not in startup:
        raise ValueError('missing ReMaple device registration')
    from recompcore.registry import Contract
    math=(root/'vendor/recomp-kit/runtime/crt_math.cpp').read_text()
    body=math.split('void ftol(X86 *c) {',1)[1].split('\n}',1)[0]
    if ('#define C(name, ...) {"msvcr80.dll", name, ARGC_CDECL, __VA_ARGS__}' not in math
            or 'C("_ftol", ftol)' not in math or 'fpop(c)' not in body or 'set_eax64(c, bits)' not in body):
        raise ValueError('unexpected x87 conversion shim')
    kit.register('msvcr80.dll','_ftol',Contract('x87',0,'crt_math.cpp::ftol',returns='EDX:EAX'))
    for op in ('Acos','Asin','Pow','Fmod'):
        kind='Unary' if op in ('Acos','Asin') else 'Binary'
        if (f'C("_CI" name, {kind.lower()}<{kind}::op, true>)' not in math
                or f'{kind[0]}("{op.lower()}", {op})' not in math):
            raise ValueError(f'unexpected x87 intrinsic shim {op}')
        kit.register('msvcr80.dll','_CI'+op.lower(),Contract('x87',0,
            f'crt_math.cpp::{kind.lower()}<{kind}::{op},true>',returns='ST(0)',
            error='errno and x87 status',blocking=False,browser='none'))
    bind_automation(kit,maple,startup)
    from recompcore.registry import check_kit_duplicates
    bind_dx_shims(kit,root/'vendor/recomp-kit')
    check_kit_duplicates(kit)
    from tools.maple_contracts import winmm_registration
    winmm_registration(maple, maple/'tools/vendor/recomp-kit')
    winmm_enabled=winmm_default((maple/'runtime/CMakeLists.txt').read_text())
    overrides = maple_bindings(maple)
    check_ordinal_bindings(overrides)
    callback_declarations=maple_callback_declarations(overrides,startup,
        (root/'vendor/recomp-kit/runtime/crt_startup.cpp').read_text(),
        (maple/'runtime/resources/lazy-wz.cpp').read_text())
    shared = startup_contracts()
    handler=('msvcr80.dll','__CxxFrameHandler3')
    seh=(root/'vendor/recomp-kit/runtime/seh.cpp').read_text()
    caller=seh.split('uint32_t call_handler(',1)[1].split('\n}',1)[0]
    binding=kit[handler]
    if (binding.convention!='cdecl' or binding.implementation!='msvc_eh.cpp::frame_handler3'
            or 'uint32_t args[] = {d->record, reg, d->context, 0};' not in caller
            or 'guest_call(c, handler, args, 4)' not in caller):
        raise ValueError('unexpected SEH dispatch')
    shared[handler]=Contract('cdecl',4,binding.implementation,returns='EXCEPTION_DISPOSITION')
    game = bf_contracts()
    declarations=json.loads((root/'docs/baselines/win32-x86.json').read_text())
    audio=json.loads((root/'docs/baselines/openal-x86.json').read_text())
    if not audio or any(not key.startswith('bf2openal.dll!') or key in declarations for key in audio):
        raise ValueError('invalid OpenAL declaration inventory')
    declarations.update(audio)
    codec=json.loads((root/'docs/baselines/zlib-x86.json').read_text())
    if not codec or any(not key.startswith('zlib122.dll!') or key in declarations for key in codec):
        raise ValueError('invalid zlib declaration inventory')
    declarations.update(codec)
    from recompcore.registry import INTERLOCKED
    interlocked=json.loads((root/'docs/baselines/interlocked-x86.json').read_text())
    if interlocked.keys()!=INTERLOCKED or INTERLOCKED.intersection(declarations):
        raise ValueError('invalid XP interlocked declaration inventory')
    declarations.update(interlocked)
    socket_cases=set(re.findall(r"case '([^']+)'",(bf/'web/offline.mjs').read_text()))
    cases = set(re.findall(r"case '([^']+)'", (bf/'web/boot.mjs').read_text()))
    for row in rows:
        key = row['dll'], row['api']
        contracts = game if row['project']=='ReBF2' else shared
        if row['project'] == 'ReMaple' and key in kit:
            row.update(asdict(kit[key]), duplicate=key in kit.duplicates)
        if row['project'] == 'ReMaple' and key in overrides:
            row['project_bindings'] = overrides[key]
            maple_winmm(row,overrides[key],enabled=winmm_enabled)
            signatures=set()
            if row.get('words') is not None:
                signatures.add((row['convention'],row['words']))
            for entry in overrides[key]:
                if 'alias_of' in entry:
                    target = tuple(entry['alias_of'].split('!',1))
                    if target in kit:
                        entry['contract'] = asdict(kit[target])
                        signatures.add((kit[target].convention,kit[target].words))
                        if kit[target].convention=='x87':
                            annotate(row,{key:kit[target]})
                            row['candidate']=kit[target].implementation
                            row['declaration']='kit ST(0), ST(1)' if target[1] in ('_CIpow','_CIfmod') else 'kit ST(0)'
                        if target in contracts:
                            annotate(row,{key:contracts[target]})
                elif entry['arguments'].isdigit():
                    signatures.add(maple_stack_binding(key,entry,startup))
                    if key==RAW_NAME:
                        row.update(declaration='ReMaple thiscall/0 this=ECX',returns='const char *',
                                   error='reject invalid descriptor',blocking=False,thread='guest',browser='none')
            if row.get('convention'):
                signatures.add((row['convention'],row['words']))
            merge_signatures(row,signatures)
        annotate(row, contracts)
        annotate_declaration(row,declarations)
        if row['project']=='ReMaple' and key in callback_declarations:
            cc,n,source=callback_declarations[key]
            if (row.get('convention'),row.get('words'),row.get('argument_bits'))!=(cc,n,[32]*n):
                raise ValueError('callback contract mismatch '+str(key))
            row['declaration']=source
        if row['project']=='ReMaple' and (key==handler or any(
                b.get('alias_of')=='!'.join(handler) for b in row.get('project_bindings',[]))):
            row['declaration']='kit seh.cpp call_handler cdecl/4 FuncInfo=EAX'
        if 'replaced_words' in row:
            row['declaration']+=' (overrides kit stdcall/'+str(row['replaced_words'])+')'
        if row['project'] == 'ReBF2' and row['api'] in cases:
            row['candidate'] = 'web/boot.mjs'  # case match alone cannot prove DLL routing
        if row['project']=='ReBF2':
            if row['dll'] in ('idirect3d9','idxdiagprovider','idxdiagcontainer') and key in contracts:
                row['candidate']='web/d3d9.mjs'
            if key==('msvcr71.dll','swprintf') and key in game and 'declaration' not in row:
                # The modern header adds a capacity argument absent from VC71.
                from tools.legacy_crt import annotate as annotate_legacy
                if row.get('argument_bits')==[] and row.get('words') is None:
                    del row['argument_bits']
                annotate_legacy([row],json.loads((root/'docs/baselines/legacy-crt.json').read_text()))
            if key in game and key not in shared and 'declaration' not in row:
                row['declaration']='ReBF2 dispatcher'
                if key[0]=='msvcr71.dll' and key[1] in ('___setlc_active_func','___unguarded_readlc_active_add_func'):
                    row['declaration']='locked MSVCR71 export cdecl/0 stack inputs'
                if row['convention']=='thiscall':
                    row['declaration']+=' this=ECX'
                    if row['api'].startswith('?CreateInstance@CBF2VoipServer@'):
                        row['argument_bits']=[32,224,32]
                if row['convention']=='x87':
                    row['declaration']+=' ST(0),ST(1)' if row['api'] in ('_CIpow','_CIfmod') else ' ST(0)'
            if row['dll'] in ('ws2_32.dll','wsock32.dll') and row['api'] in socket_cases and key in contracts:
                row['candidate']='web/offline.mjs'
            if row['dll']=='bf2openal.dll' and key in contracts:
                row['candidate']='web/audio.mjs'
            if row['dll']=='zlib122.dll' and key in contracts:
                row['candidate']='web/codec.mjs'
            if row['dll']=='dsound.dll' and key in contracts:
                row['candidate']='web/boot.mjs'
        yield row


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bf', type=Path)
    parser.add_argument('maple', type=Path)
    parser.add_argument('events', nargs='*', type=Path)
    args = parser.parse_args()
    rows = inventory({'ReBF2': bf_imports(args.bf), 'ReMaple': maple_imports(args.maple)},
                     (json.loads(line) for path in args.events for line in path.read_text().splitlines()))
    for row in enrich(rows,args.bf,args.maple):
        print(json.dumps(row, sort_keys=True))
