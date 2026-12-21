"""Extract x86 stack slots from local MinGW or OpenAL declarations and verify their decorated names."""
from pathlib import Path
import argparse
import csv
import json
import re
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from recompcore.registry import ORDINAL_NAMES

D3D9="""#include <d3d9.h>
#define D3DX_SDK_VERSION 25
#include <d3dx9.h>"""
HEADERS="""#include <winsock2.h>
#include <windows.h>
#include <aclapi.h>
#include <mmsystem.h>
#include <oleauto.h>
#include <shellapi.h>
#include <shlobj.h>
#include <commctrl.h>
#include <tlhelp32.h>
#define PSAPI_VERSION 1
#include <psapi.h>
#include <wininet.h>
#include <imm.h>
#include <mmreg.h>
#include <msacm.h>
#include <shlwapi.h>
#include <vfw.h>
#include <dsound.h>
{direct3d}
#include <dinput.h>
#undef GetProp
#include <dxdiag.h>
#include <dbghelp.h>
#include <iphlpapi.h>
#include <icmpapi.h>
#include <lm.h>
"""
DLLS=set('kernel32 user32 advapi32 ws2_32 wsock32 winmm gdi32 ole32 oleaut32 shell32 comctl32 psapi '
         'wininet imm32 msacm32 shlwapi avifil32 dsound d3d9 d3dx9_25 d3d8 dinput8 dbghelp iphlpapi icmp '
         'netapi32 version crypt32 shfolder'.split())


def com_methods(ast,keys):
    """Read C vtables only. The receiver must match its owning interface."""
    owner=None
    methods={}
    for line in ast.splitlines():
        if 'RecordDecl ' in line:
            record=re.search(r' struct (I\w+)Vtbl definition$',line)
            owner=record[1] if record else None
        if not owner or 'FieldDecl ' not in line:
            continue
        field=re.search(r" (\w+) '([^'()]+)\(\*\)\(([^'()]*)\) __attribute__\(\(stdcall\)\)'",line)
        if not field or (owner.lower(),field[1]) not in keys:
            continue
        params=field[3].split(', ')
        if params[0]!=owner+' *':
            raise ValueError('unexpected COM receiver '+owner+'.'+field[1])
        methods[owner,field[1]]=field[2].strip(),params
    return methods


def crt_signatures(compile_text,keys):
    """Check fixed C prototypes against the 32-bit legacy CRT headers."""
    headers='#define _USE_32BIT_TIME_T 1\n'+''.join(
        f'#include <{name}.h>\n' for name in
        'stdio stdlib string math time wchar float ctype wctype mbctype mbstring io direct process locale signal assert excpt setjmp sys/timeb'.split())
    wanted={(dll,api) for dll,api in keys if dll in ('msvcrt.dll','msvcr71.dll')
            and not api.startswith('_CI')}
    rows=fixed_cdecl(compile_text,headers,wanted)
    # A callback occupies one pointer slot. _ftime is a time-width macro in
    # these headers, so also check the i386 record layout before accepting it.
    compile_text(headers+'''
#undef __setusermatherr
typedef int (__cdecl *compare_callback)(const void *,const void *);
extern void __cdecl check_qsort(void *,size_t,size_t,compare_callback);
_Static_assert(__builtin_types_compatible_p(__typeof__(&check_qsort),__typeof__(&qsort)) &&
    sizeof(void *)==4 && sizeof(size_t)==4 && sizeof(compare_callback)==4, "qsort callback");
typedef int (__cdecl *math_callback)(struct _exception *);
extern void __cdecl check_math_callback(math_callback);
extern void __cdecl check_ftime(struct __timeb32 *);
_Static_assert(__builtin_types_compatible_p(__typeof__(&check_math_callback),
    __typeof__(&__setusermatherr)) && sizeof(math_callback)==4, "math callback");
_Static_assert(__builtin_types_compatible_p(__typeof__(&check_ftime), __typeof__(&_ftime)),
    "32-bit _ftime");
_Static_assert(sizeof(struct __timeb32)==12 && __builtin_offsetof(struct __timeb32,millitm)==4
    && __builtin_offsetof(struct __timeb32,timezone)==6
    && __builtin_offsetof(struct __timeb32,dstflag)==8, "timeb layout");
''','-fsyntax-only')
    for dll,api in wanted:
        if api=='qsort':
            rows[dll+'!'+api]=['void',['void *','size_t','size_t','int (__cdecl *)(const void *, const void *)'],[32]*4,'cdecl']
        if api in ('__setusermatherr','_ftime'):
            arg='struct __timeb32 *' if api=='_ftime' else 'int (__cdecl *)(struct _exception *)'
            rows[dll+'!'+api]=['void',[arg],[32],'cdecl']
    return rows


def fixed_cdecl(compile_text,headers,wanted):
    names={api for _,api in wanted}
    noreturn=set()
    types={}
    ast=compile_text(headers,'-Xclang','-ast-dump','-fsyntax-only')
    for line in ast.splitlines():
        if 'FunctionDecl ' not in line or ' implicit ' in line:
            continue
        match=re.search(r" (\w+) '([^'()]+)\(([^'()]*)\)(?: __attribute__\(\((cdecl|noreturn)\)\))?'",line)
        if not match or match[1] not in names or not match[3] or '...' in match[3]:
            continue
        api=match[1]
        if match[4]=='noreturn':
            noreturn.add(api)
        params=[] if match[3]=='void' else match[3].split(', ')
        signature=match[2].strip(),params
        if types.setdefault(api,signature)!=signature:
            raise ValueError('ambiguous cdecl prototype '+api)
    source=headers
    for api,(result,params) in sorted(types.items()):
        widths=['(sizeof('+param+')+3)/4*32' for param in params]
        attr='__attribute__((noreturn)) ' if api in noreturn else ''
        source+=f'#undef {api}\nextern {attr}{result} __cdecl check_{api}({", ".join(params) or "void"});\n'
        source+=f'_Static_assert(__builtin_types_compatible_p(__typeof__(&check_{api}),'
        source+=f'__typeof__(&{api})), "cdecl signature mismatch");\n'
        source+=f'unsigned slots_{api}[]={{'+','.join(['1',*widths])+'};\n'
    ir=compile_text(source,'-S','-emit-llvm','-o','-')
    rows={}
    for dll,api in sorted(wanted):
        if api not in types:
            continue
        result,params=types[api]
        slots=re.search(r'^@slots_'+api+r' = .*$',ir,re.M)
        widths=[int(n) for n in re.findall(r'i32 (\d+)',slots[0])][1:]
        if len(widths)!=len(params) or any(n not in (32,64) for n in widths):
            raise ValueError('unverified cdecl widths '+api)
        rows[dll+'!'+api]=[result,params,widths,'cdecl']
    return rows


def variadic_signatures(compile_text,keys):
    """Verify the fixed prefix and ellipsis together. No fixed stack total."""
    crt={'printf':['const char *'], 'fprintf':['FILE *','const char *'],
         'fscanf':['FILE *','const char *'], 'sscanf':['const char *','const char *'],
         'sprintf':['char *','const char *'], '_snprintf':['char *','size_t','const char *']}
    crt['_setjmp3']=['int *','int']
    user={'wsprintfA':['LPSTR','LPCSTR'],'wsprintfW':['LPWSTR','LPCWSTR']}
    source='#include <stdio.h>\n#include <windows.h>\n#include <setjmp.h>\n'
    rows={}
    for dll,api in sorted(keys):
        types=crt if dll in ('msvcr71.dll','msvcrt.dll') else user if dll=='user32.dll' else {}
        if api not in types:
            continue
        params=types[api]
        name='check_'+dll.split('.')[0]+'_'+api
        source+=f'#undef {api}\nextern int __cdecl {name}({", ".join(params)}, ...);\n'
        source+=f'_Static_assert(__builtin_types_compatible_p(__typeof__(&{name}),'
        source+=f'__typeof__(&{api})), "invalid variadic signature {api}");\n'
        for param in params:
            source+=f'_Static_assert(sizeof({param})==4, "unexpected slot width");\n'
        rows[dll+'!'+api]=['int',params,[32]*len(params),'cdecl','...']
    compile_text(source,'-fsyntax-only')
    return rows


def zlib_signatures(include,folder,keys):
    """Check the linked codec's C interface and every guest-visible z_stream field."""
    if '#define ZLIB_VERSION "1.3.1"' not in (folder/'zlib.h').read_text():
        raise ValueError('unexpected BF2 zlib headers')
    def compile_text(source,*flags):
        return subprocess.check_output(['clang','-target','i686-w64-windows-gnu','-isystem',str(include),
                                        '-I',str(folder),'-x','c','-',*flags],input=source,text=True)
    wanted={(dll,api) for dll,api in keys if dll=='zlib122.dll'}
    headers='#include <zlib.h>\n_Static_assert(sizeof(z_stream)==56, "guest stream size");\n'
    fields='next_in avail_in total_in next_out avail_out total_out msg state zalloc zfree opaque data_type adler reserved'
    for index,field in enumerate(fields.split()):
        headers+=f'_Static_assert(__builtin_offsetof(z_stream,{field})=={index*4}, "{field}");\n'
    rows=fixed_cdecl(compile_text,headers,wanted)
    missing={dll+'!'+api for dll,api in wanted}-rows.keys()
    if not rows or missing:
        raise ValueError('missing zlib declarations '+str(sorted(missing)))
    return rows


def openal_signatures(include,keys):
    # Check standard AL/ALC prototypes for the guest ABI, without linking a host driver.
    wanted={(dll,api) for dll,api in keys if dll=='bf2openal.dll'}
    def compile_text(source,*flags):
        return subprocess.check_output(['clang','-target','i686-w64-windows-gnu','-nostdinc',
                                        '-I',str(include),'-x','c','-',*flags],input=source,text=True)
    rows=fixed_cdecl(compile_text,'#include <AL/al.h>\n#include <AL/alc.h>\n',wanted)
    missing={dll+'!'+api for dll,api in wanted}-rows.keys()
    if not rows or missing:
        raise ValueError('incomplete OpenAL declarations '+str(sorted(missing)))
    return rows


def extract(include,keys,*,legacy=False):
    # Direct3D 8 and 9 declare conflicting types in a single translation unit.
    headers=HEADERS.format(direct3d='#include <d3d8.h>' if legacy else D3D9)
    keys={(dll,api) for dll,api in keys if (dll=='d3d8.dll')==legacy}
    keys.update((dll,name) for (dll,ordinal),name in ORDINAL_NAMES.items() if (dll,ordinal) in keys)
    aliases={}
    for dll,api in keys:
        if '::' in api and dll in ('d3d8.dll','dinput8.dll','dsound.dll'):
            owner,method=api.split('::',1)
            aliases[owner,method]=dll+'!'+api

    cmd=['clang','-target','i686-w64-windows-gnu','-isystem',str(include),'-x','c','-']
    def compile_text(source,*flags):
        return subprocess.check_output([*cmd,*flags],input=source,text=True)
    if ('winmm.dll','mciSendCommandA') in keys:
        compile_text((ROOT/'tests/mci_layout.c').read_text(),'-Werror','-fsyntax-only')
    if ('dbghelp.dll','MiniDumpWriteDump') in keys:
        compile_text((ROOT/'tests/minidump_layout.c').read_text(),'-Werror','-fsyntax-only')
    declarations=compile_text(headers,'-Xclang','-ast-dump','-fsyntax-only')
    wanted={api for dll,api in keys if dll.removesuffix('.dll') in DLLS}
    types={}
    for line in declarations.splitlines():
        if 'FunctionDecl ' not in line:
            continue
        match=re.search(r" (\w+) '([^'()]+)\(([^'()]*)\) (?:__attribute__\(\(noreturn\)\) )?__attribute__\(\(stdcall\)\)'",line)
        if not match or match[1] not in wanted:
            continue
        api=match[1]
        params=[] if match[3] in ('void','') else match[3].split(', ')
        signature=(match[2].strip(),params)
        if types.setdefault(api,signature)!=signature:
            raise ValueError('ambiguous signature '+api)
    if not types:
        raise ValueError('no x86 declarations')
    source=headers
    for api,(_,params) in sorted(types.items()):
        sizes=['(sizeof('+param+')+3)/4*32' for param in params]
        source+=f'#undef {api}\nvoid *ptr_{api}=(void*){api};\n'
        source+=f'unsigned slots_{api}[]={{'+','.join(['0',*sizes])+'};\n'
    methods=com_methods(declarations,keys|{(owner.lower(),name) for owner,name in aliases})
    for (owner,api),(result,params) in sorted(methods.items()):
        name='CoreCheck_'+owner+'_'+api
        widths=['(sizeof('+param+')+3)/4*32' for param in params]
        source+=f'#undef {api}\nextern {result} __stdcall {name}({", ".join(params)});\n'
        source+=f'_Static_assert(__builtin_types_compatible_p(__typeof__(&{name}),'
        source+=f'__typeof__((({owner}Vtbl*)0)->{api})), "COM method mismatch");\n'
        source+=f'void *ptr_{name}=(void*){name};\n'
        source+=f'unsigned slots_{name}[]={{__builtin_offsetof({owner}Vtbl,{api})/4,'+','.join(widths)+'};\n'
    ir=compile_text(source,'-S','-emit-llvm','-o','-')
    rows={}
    for dll,api in sorted(keys):
        if api not in types or dll.removesuffix('.dll') not in DLLS:
            continue
        result,params=types[api]
        slots=re.search(r'^@slots_'+api+r' = .*$',ir,re.M)
        widths=[int(n) for n in re.findall(r'i32 (\d+)',slots[0])][1:]
        decorated=re.search(r'^@ptr_'+api+r' = .*_'+api+r'@(\d+)"',ir,re.M)
        if not decorated or len(widths)!=len(params) or sum(widths)!=int(decorated[1])*8:
            raise ValueError('unverified x86 widths '+api)
        rows[dll+'!'+api]=[result,params,widths]
    for (owner,api),(result,params) in sorted(methods.items()):
        name='CoreCheck_'+owner+'_'+api
        slots=re.search(r'^@slots_'+name+r' = .*$',ir,re.M)
        index,*widths=[int(n) for n in re.findall(r'i32 (\d+)',slots[0])]
        decorated=re.search(r'^@ptr_'+name+r' = .*_'+name+r'@(\d+)"',ir,re.M)
        if not decorated or len(widths)!=len(params) or sum(widths)!=int(decorated[1])*8:
            raise ValueError('unverified x86 COM method '+name)
        if (owner.lower(),api) in keys:
            rows[owner.lower()+'!'+api]=[result,params,widths,index]
        if (owner,api) in aliases:
            rows[aliases[owner,api]]=[result,params,widths,index]
    if not legacy:
        rows.update(crt_signatures(compile_text,keys))
        rows.update(variadic_signatures(compile_text,keys))
    return rows


def interlocked_stack(instructions):
    """Validate leaf wrappers in the XP fixture. Allow a retry to the same atomic operation."""
    slots=[]
    atomic=None
    for ins in instructions:
        if ins.mnemonic=='ret':
            if not ins.op_str or atomic is None or slots!=list(range(4,4*len(slots)+1,4)):
                break
            if not 1<=len(slots)<=3 or len(slots)*4!=int(ins.op_str,0):
                break
            return len(slots)
        if ins.mnemonic=='mov':
            if match:=re.fullmatch(r'e[acd]x, dword ptr \[esp \+ (\w+)\]',ins.op_str):
                slots.append(int(match[1],0))
            elif not re.fullmatch(r'e[acd]x, (?:dword ptr \[ecx\]|0x[0-9a-f]+|1)',ins.op_str):
                break
        elif ins.mnemonic in ('lock xadd','lock cmpxchg') and atomic is None:
            atomic=ins.address
        elif ins.mnemonic=='jne' and int(ins.op_str,0)==atomic:
            continue
        elif ins.mnemonic not in ('inc','dec') or ins.op_str!='eax':
            break
    raise ValueError('unverified XP interlocked stack')


def interlocked_signatures(include,folder):
    # Header intrinsics supply types only. The DLL, not the intrinsic, pops guest arguments.
    import capstone
    import pefile
    names={'Interlocked'+op for op in ('Increment','Decrement','Exchange','ExchangeAdd','CompareExchange')}
    decoder=capstone.Cs(capstone.CS_ARCH_X86,capstone.CS_MODE_32)
    source='#include <windows.h>\n_Static_assert(sizeof(LONG)==4 && sizeof(void*)==4, "guest ABI");\n'
    rows={}
    with pefile.PE(str(folder/'kernel32.dll'),fast_load=True) as pe:
        if pe.FILE_HEADER.Machine!=0x14c:
            raise ValueError('expected i386 kernel32')
        pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_EXPORT']])
        for export in pe.DIRECTORY_ENTRY_EXPORT.symbols:
            name=(export.name or b'').decode('ascii')
            if name not in names:
                continue
            if export.forwarder or name in rows:
                raise ValueError('unexpected XP export '+name)
            n=interlocked_stack(decoder.disasm(pe.get_data(export.address,64),export.address))
            params=['volatile LONG *']+['LONG']*(n-1)
            source+=f'_Static_assert(__builtin_types_compatible_p(__typeof__(&{name}),'
            source+=f'LONG (*)({", ".join(params)})), "{name} type mismatch");\n'
            rows[name]=['LONG',params,[32]*n]
    if rows.keys()!=names:
        raise ValueError('missing XP interlocked exports')
    subprocess.run(['clang','-target','i686-w64-windows-gnu','-isystem',str(include),
                    '-x','c','-','-Werror','-fsyntax-only'],text=True,input=source,check=True)
    return {'kernel32.dll!'+name:rows[name] for name in sorted(rows)}


def verify_ordinals(folder):
    import pefile
    for dll in ('oleaut32.dll','ws2_32.dll'):
        with pefile.PE(str(folder/dll),fast_load=True) as pe:
            pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_EXPORT']])
            exports={entry.ordinal:entry.name for entry in pe.DIRECTORY_ENTRY_EXPORT.symbols}
            for (owner,ordinal),name in ORDINAL_NAMES.items():
                if owner==dll and exports.get(int(ordinal[1:]))!=name.encode('ascii'):
                    raise ValueError('unexpected export '+dll+'!'+ordinal)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('include',type=Path)
    parser.add_argument('--verify',action='store_true')
    group=parser.add_mutually_exclusive_group()
    group.add_argument('--interlocked',action='store_true',help='check XP export stacks against MinGW intrinsic types')
    group.add_argument('--zlib',type=Path,help='BF2 generated/client/src/zlib for codec prototypes only')
    group.add_argument('--openal',action='store_true',help='use the Emscripten system/include directory for OpenAL only')
    parser.add_argument('--xp-exports',type=Path,help='verify OLE Automation and Winsock export ordinals in local XP fixtures')
    args=parser.parse_args()
    if args.xp_exports:
        verify_ordinals(args.xp_exports)
    with (ROOT/'docs/plan/api-ledger.csv').open() as stream:
        keys={(row['dll'],row['api']) for row in csv.DictReader(stream)}
    if args.interlocked:
        if not args.xp_exports:
            parser.error('--interlocked requires --xp-exports')
        data=interlocked_signatures(args.include,args.xp_exports)
        output=ROOT/'docs/baselines/interlocked-x86.json'
    elif args.zlib:
        data=zlib_signatures(args.include,args.zlib,keys)
        output=ROOT/'docs/baselines/zlib-x86.json'
    elif args.openal:
        data=openal_signatures(args.include,keys)
        output=ROOT/'docs/baselines/openal-x86.json'
    else:
        data=extract(args.include,keys)
        data.update(extract(args.include,keys,legacy=True))
        output=ROOT/'docs/baselines/win32-x86.json'
    if args.verify:
        if json.loads(output.read_text())!=data:
            raise ValueError('declaration evidence changed')
    else:
        output.write_text('{\n'+',\n'.join('  '+json.dumps(k)+': '+json.dumps(v) for k,v in data.items())+'\n}\n')
    print(len(data),'declarations')
