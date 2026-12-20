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
        if (row.get('project')=='ReMaple' and row['dll']=='msvcr71.dll'
                and name in ('??3@YAXPAX@Z','??_V@YAXPAX@Z') and not row.get('declaration')):
            if (row.get('convention'),row.get('argument_bits'),row.get('returns'))!=spec:
                raise ValueError('mismatched VC71 delete alias '+name)
            row['declaration']=f'llvm-undname i686 {cc}/{words}'
        if (row.get('project')=='ReMaple' and row.get('dll') in ('msvcrt.dll','msvcr71.dll') and
                name=='??1type_info@@UAE@XZ' and row.get('convention')=='thiscall' and not row.get('declaration')):
            if spec!=('thiscall',[],'void') or row['words']!=0:
                raise ValueError('unexpected type_info destructor declaration')
            row.update(argument_bits=[],returns=result,declaration='llvm-undname i686 thiscall/0')
        if not row.get('convention') and not row.get('declaration') and not row['calls']:
            row.update(convention=cc,words=words,argument_bits=widths,returns=result,
                       declaration=f'llvm-undname i686 {cc}/{words}')


def extended(name,text):
    if signature(name,text):
        return None
    text=re.sub(r'^(?:public|protected|private): (?:static |virtual )?','',text)
    if text=='int (__cdecl * __cdecl _set_new_handler(int (__cdecl *)(unsigned int)))(unsigned int)':
        return ('cdecl',[32],'int (__cdecl *)(unsigned int)','callback pointer')
    m=re.fullmatch(r'([^()]+?) __(thiscall|cdecl|fastcall) [^()]+\(([^()]*)\)(?: const)?',text)
    if not m:
        return None
    result,cc,args=m.groups()
    if cc=='fastcall':
        if name.startswith('?create@ITextureAtlas') and args in ('void','struct IDirect3DDevice9 *'):
            return (cc,[],result,'ECX=IDirect3DDevice9 *' if args!='void' else 'no arguments')
        return None
    if not result.startswith(('class ','struct ')) or width(result):
        return None
    widths=[32]
    for arg in parameters(args):
        if arg=='class std::fpos<int>' and name.startswith('?seekpos@strstreambuf@'):
            # The checked RET 32 covers sret, the by-value fpos and one int.
            widths.append(192)
        elif width(arg):
            widths.append(width(arg))
        else:
            return None
    return cc,widths,result,'leading result pointer'


def return_evidence(project,locks):
    from tools.api_matrix import bf_imports
    texts=json.loads(FILE.read_text())
    requests={}
    for _,dll,name in bf_imports(project):
        if name in texts and extended(name,texts[name]):
            requests.setdefault(dll.lower(),set()).add(name)
    evidence=json.loads(subprocess.check_output([sys.executable,'-B','tests/cpp_returns.py'],
        input=json.dumps({dll:sorted(names) for dll,names in requests.items()}),cwd=project,text=True))
    locked={dll.lower():sha for dll,sha in locks.items()}
    if not requests or requests.keys()!=evidence.keys():
        raise ValueError('incomplete C++ fixture')
    for dll,group in evidence.items():
        if group['sha256']!=locked[dll] or group['entries'].keys()!=requests[dll]:
            raise ValueError('unexpected C++ exports '+dll)
    return evidence


def annotate_returns(rows,table,evidence):
    remaining={(dll,name):entry for dll,group in evidence.items() for name,entry in group['entries'].items()}
    for row in rows:
        name=row['api']
        if row['project']!='ReBF2' or name not in table:
            continue
        spec=extended(name,table[name])
        if not spec:
            continue
        key=row['dll'],name
        entry=remaining.pop(key,None)
        cc,bits,result,detail=spec
        words=sum(bits)//32
        if (not entry or type(entry['pop']) is not int or entry['pop']!=(4*words if cc=='thiscall' else 0)
                or (cc=='cdecl' and bits[0:1]==[32] and detail=='leading result pointer' and entry.get('reads')!=words)
                or row.get('convention') or row.get('calls') or not row['owners']):
            raise ValueError(('unverified C++ stack',key))
        row.update(convention=cc,argument_bits=bits,words=words,returns=result,
                   declaration=f'llvm-undname i686 {cc}/{words} + pinned RET {entry["pop"]}, {detail}')
    if remaining:
        raise ValueError('unmatched C++ evidence')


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
