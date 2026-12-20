"""Recover x86 MSVC scalar signatures from the projects' imported symbols."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
FILE=ROOT/'docs/baselines/msvc-imports.json'


def declarations(names,tool):
    if not names or any(not re.fullmatch(r'\?\S+',n) for n in names):
        raise ValueError('invalid MSVC names')
    result=subprocess.run([tool],input='\n'.join(sorted(names))+'\n',check=True,
                          text=True,capture_output=True)
    output=[s for s in result.stdout.splitlines() if s]
    if len(output)!=2*len(names) or output[::2]!=sorted(names):
        raise ValueError('unexpected llvm-undname output')
    return dict(zip(output[::2],output[1::2]))


def parameters(args):
    if args=='void':
        return []
    result=[]
    depth=0
    start=0
    for i,c in enumerate(args):
        if c=='<':
            depth+=1
        elif c=='>':
            depth-=1
            if depth<0:
                raise ValueError(args)
        elif c==',' and not depth:
            result.append(args[start:i].strip())
            start=i+1
    if depth:
        raise ValueError(args)
    return result+[args[start:].strip()]


def width(name):
    # Count four-byte stack slots, not the in-memory size of char or bool.
    if name.endswith((' *',' **',' &',' *const')) or name in ('bool','char','wchar_t','float'):
        return 32
    if re.fullmatch(r'(?:(?:unsigned|signed) )?(?:char|short|int|long)',name):
        return 32
    if name in ('double','__int64','unsigned __int64'):
        return 64
    return None


def signature(name,text):
    # The only nested declarator accepted here is a single non-member
    # callback argument. Member pointers and aggregate returns need layout
    # information beyond what is encoded in a decorated name.
    text=re.sub(r'^(?:public|protected|private): (?:static |virtual )?','',text)
    callback=re.fullmatch(r'([^()]+)__(thiscall|cdecl|stdcall) ([^()]+)\('
                          r'([^()]+) \(__cdecl \*\)\([^()]*\)\)(?: const)?',text)
    if callback:
        result=callback[1].strip()
        if (callback[4]=='void' or len(parameters(callback[4]))==1) and (result=='void' or width(result)):
            return callback[2],[32],result
        return None
    m=re.fullmatch(r'([^()]*)__(thiscall|cdecl|stdcall) ([^()]+)\(([^()]*)\)(?: const)?',text)
    if not m or text.count('__thiscall')+text.count('__cdecl')+text.count('__stdcall')!=1:
        return None
    result,cc,_,args=m.groups()
    result=result.strip()
    if not result and cc=='thiscall' and name.startswith(('??0','??1')):
        result='this' if name.startswith('??0') else 'void'
    elif result!='void' and width(result) is None:
        return None
    widths=[width(arg) for arg in parameters(args)]
    if None in widths:
        return None
    return cc,widths,result


def annotate(rows,table):
    names={r['api'] for r in rows if r['owners'] and r['api'].startswith('?')}
    if names!=table.keys():
        raise ValueError(('changed MSVC imports',names^table.keys()))
    for row in rows:
        name=row['api']
        if name not in table:
            continue
        spec=signature(name,table[name])
        if not spec:
            continue
        cc,widths,result=spec
        words=sum(widths)//32
        if row.get('convention') and (row['convention']!=cc or
                row.get('words') not in (None,words) or
                row.get('argument_bits') and row['argument_bits']!=widths):
            raise ValueError(('MSVC declaration mismatch',name,spec,row.get('convention'),row.get('words')))
        if not row.get('convention') and not row.get('declaration') and not row['calls']:
            row.update(convention=cc,words=words,argument_bits=widths,returns=result,
                       declaration=f'llvm-undname i686 {cc}/{words}')


if __name__=='__main__':
    sys.path.insert(0,str(ROOT))
    from tools.api_matrix import bf_imports,maple_imports
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bf',type=Path)
    parser.add_argument('maple',type=Path)
    parser.add_argument('--tool',default='llvm-undname')
    parser.add_argument('--write',action='store_true')
    args=parser.parse_args()
    names={n for rows in [bf_imports(args.bf),maple_imports(args.maple)]
           for _,_,n in rows if n.startswith('?')}
    table=declarations(names,args.tool)
    if args.write:
        FILE.write_text(json.dumps(table,indent=2,sort_keys=True)+'\n')
    elif json.loads(FILE.read_text())!=table:
        raise ValueError('changed decorated imports')
    print(len(table),'symbols',sum(signature(k,v) is not None for k,v in table.items()),'scalar signatures')
