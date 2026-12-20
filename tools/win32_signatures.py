"""Extract x86 stack slots from local MinGW declarations and verify their decorated names."""
from pathlib import Path
import argparse
import csv
import json
import re
import subprocess

ROOT=Path(__file__).resolve().parents[1]
HEADERS="""#include <winsock2.h>
#include <windows.h>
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
#include <d3d9.h>
#include <dinput.h>
#include <dbghelp.h>
#include <iphlpapi.h>
#include <icmpapi.h>
#include <lm.h>
"""
DLLS=set('kernel32 user32 advapi32 ws2_32 wsock32 winmm gdi32 ole32 oleaut32 shell32 comctl32 psapi '
         'wininet imm32 msacm32 shlwapi avifil32 dsound d3d9 dinput8 dbghelp iphlpapi icmp '
         'netapi32 version crypt32 shfolder'.split())


def extract(include,keys):
    cmd=['clang','-target','i686-w64-windows-gnu','-isystem',str(include),'-x','c','-']
    def compile_text(source,*flags):
        return subprocess.check_output([*cmd,*flags],input=source,text=True)
    declarations=compile_text(HEADERS,'-Xclang','-ast-dump','-fsyntax-only')
    wanted={api for dll,api in keys if dll.removesuffix('.dll') in DLLS}
    types={}
    for line in declarations.splitlines():
        if 'FunctionDecl ' not in line:
            continue
        match=re.search(r" (\w+) '([^'()]+)\(([^'()]*)\) __attribute__\(\(stdcall\)\)'",line)
        if not match or match[1] not in wanted:
            continue
        api=match[1]
        params=[] if match[3] in ('void','') else match[3].split(', ')
        signature=(match[2].strip(),params)
        if types.setdefault(api,signature)!=signature:
            raise ValueError('ambiguous signature '+api)
    if not types:
        raise ValueError('no x86 declarations')
    source=HEADERS
    for api,(_,params) in sorted(types.items()):
        sizes=['(sizeof('+param+')+3)/4*32' for param in params]
        source+=f'#undef {api}\nvoid *ptr_{api}=(void*){api};\n'
        source+=f'unsigned slots_{api}[]={{'+','.join(['0',*sizes])+'};\n'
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
    return rows


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('include',type=Path)
    parser.add_argument('--verify',action='store_true')
    args=parser.parse_args()
    with (ROOT/'docs/plan/api-ledger.csv').open() as stream:
        keys={(row['dll'],row['api']) for row in csv.DictReader(stream)}
    data=extract(args.include,keys)
    output=ROOT/'docs/baselines/win32-x86.json'
    if args.verify:
        if json.loads(output.read_text())!=data:
            raise ValueError('declaration evidence changed')
    else:
        output.write_text('{\n'+',\n'.join('  '+json.dumps(k)+': '+json.dumps(v) for k,v in data.items())+'\n}\n')
    print(len(data),'declarations')
