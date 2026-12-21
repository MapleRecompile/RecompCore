"""Attribute the historic BF2 directory differences without relaxing the startup gate."""
import hashlib
import json

REFERENCE='bf6576619d77b249213669b7037bdde2cc0b6b5e'
API='KERNEL32.dll!CreateDirectoryW'


def restore_resolver(reference,current):
    norm=[line for line in reference.splitlines() if line.startswith('    const norm=p=>')]
    target="            const p=norm(s.endsWith('W')?wideStr(a):str(a))"
    if len(norm)!=1 or current.count(target)!=1 or 'legacyNorm' in current:
        raise ValueError('unexpected directory resolver')
    legacy=norm[0].replace('const norm=', 'const legacyNorm=')
    return current.replace(target,legacy+'\n'+target.replace('p=norm(', "p=(s==='CreateDirectoryW'?legacyNorm:norm)("))


def instrument(audit):
    # Never export actual guest path strings. Keep the exact per-call hash unchanged.
    start='        const h=createHash'
    end="            globalThis.audit.push([key,h.digest('hex')])"
    if audit.count(start)!=1 or audit.count(end)!=1:
        raise ValueError('directory audit hook mismatch')
    return audit.replace(start,'''        const initialError=get(teb+52)
'''+start).replace(end,'''            const item=[key,h.digest('hex')]
            if(name==='CreateDirectoryW'){
                const path=wideStr(a).replaceAll(String.fromCharCode(92),'/')
                const form=!path?'empty':path==='/'?'root':path.startsWith('//?/')?'extended':'other'
                item.push([form,initialError,result,get(teb+52)])
            }
            globalThis.audit.push(item)''')


def compare(old,current,control,archive,latest):
    if not old or len(old)!=len(current) or control!=old:
        raise ValueError('counterfactual failed to reproduce legacy startup')
    def verify(rows,baseline):
        raw=json.dumps([r[:2] for r in rows],separators=(',',':')).encode()
        if hashlib.sha256(raw).hexdigest()!=baseline['trace']:
            raise ValueError('startup trace differs from frozen evidence')
    verify(old,archive)
    verify(current,latest)
    result=[]
    for index,(a,b) in enumerate(zip(old,current)):
        if a==b:continue
        if (a[0]!=API or b[0]!=API or len(a)!=3 or len(b)!=3 or a[2][0]!=b[2][0]
                or a[2][0] not in ('empty','root','extended') or a[2][1:]==b[2][1:]):
            raise ValueError('unexpected startup difference at '+str(index))
        result.append(dict(index=index,form=a[2][0],before=a[2][1:],after=b[2][1:]))
    if not result:raise ValueError('missing directory differences')
    return dict(wasm=archive['wasm'],reference=REFERENCE,legacy_trace=archive['trace'],
                current_trace=latest['trace'],calls=len(old),control_matches=len(old),
                fields=['incoming_last_error','return','last_error'],differences=result)
