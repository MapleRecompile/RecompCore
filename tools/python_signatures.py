"""Verify the embedded BF2 Python ABI using the upstream Win32 headers."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile

ROOT=Path(__file__).resolve().parents[1]
FILE=ROOT/'docs/baselines/python234-x86.json'
ARCHIVE='5a667e58cbbe20bcd3897be3e2051530ec2589734402ceaaca8cdf2f337dba46'
DLL='dice_py.dll'


def extract(archive,include,names):
    if hashlib.sha256(archive.read_bytes()).hexdigest()!=ARCHIVE:
        raise ValueError('expected official Python-2.3.4.tgz')
    with tempfile.TemporaryDirectory(prefix='core-python-abi-') as tmp:
        with tarfile.open(archive,'r:gz') as tar:
            for entry in tar:
                match=re.fullmatch(r'Python-2\.3\.4/(?:Include/([\w.]+\.h)|PC/(pyconfig\.h))',entry.name)
                if match and entry.isfile():
                    path=Path(tmp)/(match[1] or match[2])
                    with path.open('xb') as out:
                        out.write(tar.extractfile(entry).read())
        cmd=['clang','-target','i686-w64-windows-gnu','-isystem',str(include),'-I',tmp,'-x','c','-']
        source='#include <Python.h>\n_Static_assert(PY_VERSION_HEX==0x020304f0 && sizeof(void *)==4,"Python ABI");\n'
        ast=subprocess.check_output([*cmd,'-Xclang','-ast-dump','-fsyntax-only'],text=True,input=source)
        data={}
        functions={}
        for line in ast.splitlines():
            m=re.match(r"^[|`]-([A-Za-z]+)Decl .*? (\w+) '([^']+)'",line)
            if not m or m[2] not in names:
                continue
            kind,name,typ=m.groups()
            if kind=='Var':
                data[name]=typ
                continue
            if kind!='Function':
                continue
            result,params=typ[:-1].split('(',1)
            args=[] if params=='void' else params.split(', ')
            variadic=args[-1:]==['...']
            if variadic:
                args.pop()
            if not typ.endswith(')') or any(not x for x in args):
                raise ValueError(typ)
            sig=dict(result=result.strip(),args=args,variadic=variadic)
            if functions.setdefault(name,sig)!=sig:
                raise ValueError('conflicting declarations '+name)
        if data.keys()&functions.keys() or data.keys()|functions.keys()!=names:
            raise ValueError(('unresolved imports',names-data.keys()-functions.keys()))
        for name,typ in data.items():
            source+=f'_Static_assert(__builtin_types_compatible_p(__typeof__({name}),{typ}),"{name}");\n'
        for name,sig in functions.items():
            args=sig['args']+(['...'] if sig['variadic'] else [])
            source+=f'extern {sig["result"]} __cdecl check_{name}({", ".join(args) or "void"});\n'
            source+=f'_Static_assert(__builtin_types_compatible_p(__typeof__(&{name}),__typeof__(&check_{name})),"{name}");\n'
            sig['bits']=[]
            for arg in sig['args']:
                bits=64 if arg=='double' else 32
                source+=f'_Static_assert(((sizeof({arg})+3)/4)*32=={bits},"{name}");\n'
                sig['bits'].append(bits)
        subprocess.run([*cmd,'-fsyntax-only'],text=True,input=source,check=True)
    return dict(archive=ARCHIVE,data=data,functions=functions)


def annotate(rows,report,kinds):
    imports={r['api']:r for r in rows if r['project']=='ReBF2' and r['dll']==DLL and r['owners']}
    funcs=report['functions']
    data=report['data']
    if (report['archive']!=ARCHIVE or kinds['python']!='2.3.4' or kinds['forwarded']
            or kinds['total']!=len(imports) or set(kinds['data'])!=data.keys()
            or data.keys()&funcs.keys() or data.keys()|funcs.keys()!=imports.keys()):
        raise ValueError('Python imports and PE exports disagree')
    for name,typ in data.items():
        row=imports[name]
        if row.get('convention') or not row.get('declaration','').startswith('i386 PE data export'):
            raise ValueError('unexpected Python data binding '+name)
        row['declaration']+=' CPython 2.3.4 '+typ
    for name,sig in funcs.items():
        row=imports[name]
        bits=sig['bits']
        variadic=sig['variadic']
        words=None if variadic else sum(bits)//32
        if (type(variadic) is not bool or not sig['result'] or not isinstance(bits,list)
                or bits!=[64 if t=='double' else 32 for t in sig['args']]
                or row.get('convention','cdecl')!='cdecl' or row.get('words',words)!=words
                or row.get('argument_bits',bits)!=bits or row.get('returns',sig['result'])!=sig['result']):
            raise ValueError('Python ABI conflict '+name)
        row.update(convention='cdecl',words=words,argument_bits=bits,returns=sig['result'],
                   declaration=f'CPython 2.3.4 i686 cdecl/{sum(bits)//32}'+('+...' if variadic else ''))


if __name__=='__main__':
    sys.path.insert(0,str(ROOT))
    from tools.api_matrix import bf_imports
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bf',type=Path)
    parser.add_argument('archive',type=Path)
    parser.add_argument('include',type=Path)
    parser.add_argument('--write',action='store_true')
    args=parser.parse_args()
    names={name for _,dll,name in bf_imports(args.bf) if dll.lower()==DLL}
    report=extract(args.archive,args.include,names)
    if args.write:
        FILE.write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
    elif report!=json.loads(FILE.read_text()):
        raise ValueError('changed Python ABI')
    print(len(report['functions']),'functions',len(report['data']),'objects')
