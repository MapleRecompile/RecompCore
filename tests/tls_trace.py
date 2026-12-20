"""Instrument private kernel copies only. No guest values leave the temporary run."""
from collections import Counter
import re


def clear_reference(code):
    # A second control for the documented TlsGetValue success semantics.
    # Do not apply the candidate bitmap check, locking or other TLS changes.
    for base in ('cur_tls_base()', 't_me->tls'):
        marker=f'    set_eax(c, i < TLS_SLOTS ? rd32({base} + 4 * i) : 0);'
        if code.count(marker)!=1:
            raise ValueError('unknown legacy TlsGetValue')
        code=code.replace(marker,'    if (i < TLS_SLOTS) set_last_error(0);\n'+marker)
    return code


def instrument(code):
    for prefix,kind,operations in [('k_','void',['Alloc','Free','GetValue','SetValue']),
                                   ('kf_','bool',['GetValue','SetValue'])]:
        for op in operations:
            name=prefix+'Tls'+op
            signature=f'{kind} {name}(X86 *c)'
            original,=re.findall('^'+re.escape(signature)+r' \{.*?^\}',code,re.M|re.S)
            impl=original.replace(name+'(', 'observed_'+name+'(',1)
            invoke=f'observed_{name}(c);'
            tid='cur_thread_id()'
            if kind=='bool':
                invoke=f'if (!observed_{name}(c)) return false;'
                tid='t_me->id'
            index='c->r[R_EAX]' if op=='Alloc' else 'arg(c,0)'
            value='arg(c,1)' if op=='SetValue' else '0u'
            # Post-handler, before the trampoline pops the guest return and arguments.
            fields=[tid,index,value,'rd32(sp)','c->eip',*[f'c->r[{i}]' for i in range(8)],
                    'prior','get_last_error()']
            trace=f'''{signature} {{
    const uint32_t sp=c->r[R_ESP], prior=get_last_error();
    uint32_t preserved[7];
    std::memcpy(preserved,c->r+1,sizeof preserved);
    {invoke}
    if (std::memcmp(preserved,c->r+1,sizeof preserved)) std::abort();
    std::fprintf(stderr,"S11_TLS {op} {' '.join(['%08x']*len(fields))}\\n",{','.join(fields)});
    {'return true;' if kind=='bool' else ''}
}}'''
            code=code.replace(original,impl+'\n'+trace)
    return code


def verify(guest):
    expected=Counter()
    for line in guest['counts']:
        if m:=re.fullmatch(r'S8_API kernel32.dll!Tls(Alloc|Free|GetValue|SetValue) (\d+)',line):
            expected[m[1]]+=int(m[2])
    actual=Counter()
    for line in guest['tls']:
        if not re.fullmatch(r'S11_TLS (Alloc|Free|GetValue|SetValue)( [0-9a-f]{8}){15}',line):
            raise ValueError('malformed TLS observation')
        actual[line.split()[1]]+=1
    if not all(expected[op] for op in ('Alloc','GetValue','SetValue')) or expected!=actual:
        raise ValueError(('TLS trace incomplete',expected,actual))
    return guest['tls']


def compare_tls(left,right):
    a,b=verify(left),verify(right)
    mismatches=Counter()
    first=None
    ecx_samples=[]
    for i,(x,y) in enumerate(zip(a,b)):
        if x!=y:
            fields=['marker','op','thread','slot','value','return','eip','eax','ecx','edx',
                    'ebx','esp','ebp','esi','edi','prior_error','last_error']
            diff=[key for key,u,v in zip(fields,x.split(),y.split()) if u!=v]
            if first is None:
                first=(i,x.split()[1],diff)
            mismatches.update(diff)
            if 'ecx' in diff and len(ecx_samples)<3:
                ecx_samples.append((i,x.split()[5]))
            if x.split()[1]=='GetValue' and 'last_error' in diff:
                old,new=x.split(),y.split()
                if old[-1]==old[-2] and new[-1]=='00000000':
                    mismatches['legacy_preserved_new_cleared']+=1
    if first is not None:
        raise ValueError(('TLS state mismatch',first,mismatches,len(a),len(b),ecx_samples))
    if len(a)!=len(b):
        raise ValueError('different TLS call counts')
    print('TLS returns compared',len(a),flush=True)


def shadow_getters(code,legacy):
    """Run read-only legacy getters on the same register state under the slot lock."""
    for prefix,kind,base in [('k_','void','cur_tls_base()'),('kf_','bool','t_me->tls')]:
        name=prefix+'TlsGetValue'
        signature=f'{kind} {name}(X86 *c)'
        pattern='^'+re.escape(signature)+r' \{.*?^\}'
        old,=re.findall(pattern,legacy,re.M|re.S)
        new,=re.findall(pattern,code,re.M|re.S)
        # Only call the pinned, read-only body on the clone. Its LastError
        # is checked separately from the documented successful read result.
        expected=(['if (!t_me)','return false;','const uint32_t i = arg(c, 0);']
                  if prefix=='kf_' else ['uint32_t i = arg(c, 0);'])
        expected.append(f'set_eax(c, i < TLS_SLOTS ? rd32({base} + 4 * i) : 0);')
        if prefix=='kf_':
            expected.append('return true;')
        if [line.strip() for line in old.splitlines()[1:-1]]!=expected:
            raise ValueError('unreviewed legacy TLS read')
        point=f'    set_last_error(0);\n    set_eax(c, rd32({base} + 4 * i));'
        if new.count(point)!=1 or 'core_tls_mutex' not in new.partition(point)[0]:
            raise ValueError('unprotected TLS read')
        invoke=f'shadow_{name}(&copy);' if kind=='void' else f'if (!shadow_{name}(&copy)) std::abort();'
        body=f'''    X86 copy=*c;
    const uint32_t saved_error=get_last_error();
    {invoke}
    if (get_last_error()!=saved_error) std::abort();
{point}
    if (get_last_error()!=0 || c->eip!=copy.eip ||
        std::memcmp(c->r,copy.r,sizeof c->r)) std::abort();'''
        code=code.replace(new,old.replace(name+'(','shadow_'+name+'(',1)+'\n'+new.replace(point,body))
    return code


def audit_shadow(guest):
    rows=verify(guest)
    allocated=set()
    reads=changes=0
    for line in rows:
        _,op,*values=line.split()
        words=[int(v,16) for v in values]
        slot=words[1]
        if op=='Alloc':
            if slot>=64 or slot in allocated:
                raise ValueError('unexpected allocated slot')
            allocated.add(slot)
        elif slot not in allocated:
            raise ValueError('unobserved TLS allocation')
        elif op=='Free':
            allocated.remove(slot)
        elif op=='GetValue':
            if words[-1]:
                raise ValueError('read did not clear LastError')
            reads+=1
            changes+=int(words[-2]!=0)
    print('same-input TLS reads',reads,'cleared nonzero LastError',changes,flush=True)
