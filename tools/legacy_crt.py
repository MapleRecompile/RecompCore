"""Cross-check Wine 10.0 dlls/{name}/{name}.spec with MinGW i686 imports."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

FILE=Path(__file__).resolve().parents[1]/'docs/baselines/legacy-crt.json'
HASHES={'msvcr71':'e42bd915403a1d5cd63ae9c78976a8554f46f8015f9a4c0a6cb6673b9a2eddd7',
        'msvcrt':'d332ca4927d9e0ec5173aa71375c844ce0d921acb1aea27cc5397542ef528851'}
COMMON={'__CxxFrameHandler','_adjust_fdiv','_except_handler3','_purecall'}
VC71=set('''_CxxThrowException _Getdays _Getmonths _Gettnames _Strftime ___lc_collate_cp_func
__crtCompareStringA __crtCompareStringW __crtGetStringTypeW __crtLCMapStringA __crtLCMapStringW
__security_error_handler _amsg_exit _callnewh _iob _local_unwind2 _lock _unlock swprintf'''.split())
HEADERS={'_Getdays':('char *','void'),'_Getmonths':('char *','void'),'_Gettnames':('void *','void'),
         '_Strftime':('size_t','char *,size_t,const char *,const struct tm *,void *'),
         'swprintf':('int','wchar_t *,const wchar_t *,...')}


def verify_headers(include):
    src='#define _USE_32BIT_TIME_T 1\n#include <time.h>\n#include <xlocinfo.h>\n#include <wchar.h>\n'
    for name,(result,args) in HEADERS.items():
        # The old DLL exports the two-argument prefix as swprintf, while
        # MinGW's modern swprintf wrapper has an additional capacity.
        target='_swprintf' if name=='swprintf' else name
        src+=f'extern {result} __cdecl check{name}({args});\n'
        src+=f'_Static_assert(__builtin_types_compatible_p(__typeof__(&check{name}),__typeof__(&{target})), "{name}");\n'
    subprocess.run(['clang','-target','i686-w64-windows-gnu','-isystem',include,'-x','c','-','-fsyntax-only'],
                   input=src,text=True,check=True)


def parse(name,spec,symbols):
    matches=re.findall(r'^@ (cdecl|stdcall|varargs|extern) (?:-(?:arch=i386|norelay) )*'
                       +re.escape(name)+r'(?:\(([^)]*)\))?(?= |$)(.*)$',spec,re.M)
    if len(matches)!=1:
        raise ValueError('missing or ambiguous export '+name)
    kind,args,target=matches[0]
    if kind=='extern':
        if ('I','__imp__'+name) not in symbols or ('T','_'+name) in symbols:
            raise ValueError('unexpected data symbol '+name)
        return {'data':True}
    params=args.split()
    if set(params)-{'ptr','long','str','wstr'}:
        raise ValueError('unsupported width '+name)
    symbol='_'+name
    if kind=='stdcall':
        symbol+='@'+str(len(params)*4)
    if name=='swprintf':
        if target.strip()!='_swprintf' or kind!='varargs':
            raise ValueError('unexpected legacy wide formatter')
        symbol='__swprintf'
    if ('T',symbol) not in symbols or ('I','__imp_'+symbol) not in symbols:
        raise ValueError('unexpected i386 decoration '+name)
    entry=dict(convention='cdecl' if kind=='varargs' else kind)
    # Internal NLS helper tails vary across CRT revisions.
    if not name.startswith('__crt'):
        entry['argument_bits']=[32]*len(params)
        entry['words']=None if kind=='varargs' else len(params)
    if name in HEADERS:
        result,types=HEADERS[name]
        if len(params)!=sum(p not in ('void','...') for p in types.split(',')):
            raise ValueError('header mismatch '+name)
        entry['returns']=result
    return entry


def extract(folder,root,nm):
    verify_headers(root/'include')
    rows={}
    for dll,digest in HASHES.items():
        data=(folder/(dll+'.spec')).read_bytes()
        if hashlib.sha256(data).hexdigest()!=digest:
            raise ValueError('wrong Wine spec '+dll)
        lib='libmsvcrt-os.a' if dll=='msvcrt' else 'libmsvcr71.a'
        listing=subprocess.check_output([nm,root/'lib'/lib],text=True)
        symbols=set(re.findall(r'^\w+ ([IT]) (\S+)$',listing,re.M))
        for api in COMMON | (VC71 if dll=='msvcr71' else set()):
            rows[dll+'.dll!'+api]=parse(api,data.decode(),symbols)
    return rows


def annotate(rows,report):
    for row in rows:
        name=row['api']
        key=row['dll']+'!'+name
        if key not in report or not row['owners']:
            continue
        entry=report[key]
        if entry.get('data'):
            if row.get('convention') or row.get('calls') or (row.get('declaration') and 'data export' not in row['declaration']):
                raise ValueError('unexpected callable '+key)
            row.setdefault('declaration','Wine 10 + MinGW i686 data export')
            continue
        for field,value in entry.items():
            if field in row and row[field] not in (None,'unknown',value):
                raise ValueError('conflicting CRT '+field+' '+key)
            row[field]=value
        if not row.get('declaration'):
            scope='convention only' if 'words' not in entry else 'fixed prefix' if entry['words'] is None else 'stack slots'
            row['declaration']='Wine 10 + MinGW i686 '+scope


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('specs',type=Path)
    parser.add_argument('mingw',type=Path)
    parser.add_argument('--nm',default='llvm-nm')
    parser.add_argument('--write',action='store_true')
    args=parser.parse_args()
    report=extract(args.specs,args.mingw,args.nm)
    if args.write:
        FILE.write_text(json.dumps(report,sort_keys=True,indent=2)+'\n')
    elif report!=json.loads(FILE.read_text()):
        raise ValueError('legacy CRT evidence changed')
    print(len(report),'CRT symbols')
