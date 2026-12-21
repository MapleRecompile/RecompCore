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
            original,=re.findall('^'+re.escape(signature)+r' \{.*?^\}$',code,re.M|re.S)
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
                    's11_ecx_writer()','s11_ecx_origin(c->r[R_ECX])','prior','get_last_error()']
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
    return 'extern "C" unsigned s11_ecx_writer(); extern "C" unsigned s11_ecx_origin(unsigned);\n'+code


def verify(guest):
    expected=Counter()
    for line in guest['counts']:
        if m:=re.fullmatch(r'S8_API kernel32.dll!Tls(Alloc|Free|GetValue|SetValue) (\d+)',line):
            expected[m[1]]+=int(m[2])
    actual=Counter()
    for line in guest['tls']:
        if not re.fullmatch(r'S11_TLS (Alloc|Free|GetValue|SetValue)( [0-9a-f]{8}){17}',line):
            raise ValueError('malformed TLS observation')
        actual[line.split()[1]]+=1
    if not all(expected[op] for op in ('Alloc','GetValue','SetValue')) or expected!=actual:
        raise ValueError(('TLS trace incomplete',expected,actual))
    return guest['tls']


def paired_ecx(row):
    return (row[1]=='GetValue' and row[-3]!='00000000'
            and row[5] in ('00f38d18','00f38d2f','00f38d31')
            and row[-4] in ('00f3c0ad','00f38d7e','00f3f25c'))


def compare_tls(left,right,*,paired_inputs=False):
    a,b=verify(left),verify(right)
    mismatches=Counter()
    first=None
    ecx_sources=Counter()
    paired=0
    for i,(x,y) in enumerate(zip(a,b)):
        if x!=y:
            fields=['marker','op','thread','slot','value','return','eip','eax','ecx','edx',
                    'ebx','esp','ebp','esi','edi','ecx_writer','ecx_origin','prior_error','last_error']
            diff=[key for key,u,v in zip(fields,x.split(),y.split()) if u!=v]
            # Compare the identity of a process-specific input separately from
            # raw equality. Both Workers must independently observe a register
            # preserved by the handler and the same encoded result at the POP.
            row=x.split()
            if diff==['ecx'] and paired_ecx(row):
                paired+=1
                if paired_inputs:
                    continue
            if first is None:
                first=(i,x.split()[1],diff)
            mismatches.update(diff)
            if 'ecx' in diff:
                ecx_sources[x.split()[5],x.split()[-4],y.split()[-4]]+=1
            if x.split()[1]=='GetValue' and 'last_error' in diff:
                old,new=x.split(),y.split()
                if old[-1]==old[-2] and new[-1]=='00000000':
                    mismatches['legacy_preserved_new_cleared']+=1
    if paired or ecx_sources:
        print('ECX from matching EncodePointer calls and POP sites',paired,
              'mode','paired inputs' if paired_inputs else 'raw',flush=True)
    if first is not None:
        raise ValueError(('TLS state mismatch',first,mismatches,len(a),len(b),ecx_sources))
    if len(a)!=len(b):
        raise ValueError('different TLS call counts')
    print('TLS returns compared',len(a),flush=True)


def shadow_getters(code,legacy):
    """Run read-only legacy getters on the same register state under the slot lock."""
    for prefix,kind,base in [('k_','void','cur_tls_base()'),('kf_','bool','t_me->tls')]:
        name=prefix+'TlsGetValue'
        signature=f'{kind} {name}(X86 *c)'
        pattern='^'+re.escape(signature)+r' \{.*?^\}$'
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
    print('paired TLS calls',Counter(line.split()[1] for line in rows),'reads',reads,'cleared nonzero LastError',changes,flush=True)


def shadow_mutations(code,legacy):
    """Run legacy operations on a copied bitmap and capture their write intent.

    Do not write twice to the live guest. The new body executes under its own
    lock and is checked before releasing it, including early returns.
    """
    def function(source, signature):
        body,=re.findall('^'+re.escape(signature)+r' \{(.*?)^\}',source,re.M|re.S)
        return body

    reserve=function(legacy,'uint32_t tls_reserve_slot()')
    clear='void tls_clear_slot_everywhere(uint32_t i)'
    clear_body=function(code,clear)
    marker='        wr32(t->tls + 4 * i, 0);'
    if clear_body.count(marker)!=1:
        raise ValueError('unexpected TLS clearing loop')
    code=code.replace(clear_body,clear_body.replace(marker,'''        {
            wr32(t->tls + 4 * i, 0);
            if (rd32(t->tls + 4 * i)!=0) std::abort();
        }'''))
    for op in ('k_TlsAlloc','k_TlsFree','k_TlsSetValue','kf_TlsSetValue'):
        fast=op.startswith('kf_')
        kind='bool' if fast else 'void'
        signature=f'{kind} {op}(X86 *c)'
        old=function(legacy,signature)
        new=function(code,signature)
        boundary=('if (!held || i >= TLS_SLOTS || !g_tls_used[i]) return false;' if fast
                  else 'std::lock_guard<std::mutex> held(core_tls_mutex);')
        if new.count(boundary)!=1 or (fast and 'core_tls_mutex' not in new):
            raise ValueError('unprotected TLS mutation')
        start,body=new.split(boundary)
        # Only the configured legacy functions may run here. Their mutable
        # dependencies are shadowed inside the reference lambda.
        write='wr32(' if op.endswith('SetValue') else 'tls_clear_slot_everywhere('
        if old.count(write)!=1 or body.count(write)!=1:
            raise ValueError('unexpected TLS write count')
        action='''auto wr32=[&](uint32_t address,uint32_t value){
            if (!pending || address!=target || value!=data) std::abort();
            pending=false;
            ::wr32(address,value);
            if (rd32(address)!=value) std::abort();
        };''' if op.endswith('SetValue') else '''auto actual_clear=[&](uint32_t slot){
            if (!pending || target!=slot) std::abort();
            pending=false;
            tls_clear_slot_everywhere(slot);
        };'''
        if not op.endswith('SetValue'):
            body=body.replace(write,'actual_clear(')
        begin='if (!' if fast else ''
        end=') std::abort();' if fast else ';'
        paired=f'''{start}{boundary}
    X86 copy=*c;
    bool bitmap[TLS_SLOTS];
    for(unsigned n=0;n<TLS_SLOTS;++n) bitmap[n]=g_tls_used[n];
    uint32_t error=get_last_error(), target=0, data=0;
    bool pending=false;
    auto reference=[&](X86 *c)->{kind}{{
        auto &g_tls_used=bitmap;
        auto set_last_error=[&](uint32_t e){{error=e;}};
        auto tls_reserve_slot=[&]()->uint32_t{{{reserve}}};
        auto tls_clear_slot_everywhere=[&](uint32_t slot){{target=slot;pending=true;}};
        auto wr32=[&](uint32_t address,uint32_t value){{target=address;data=value;pending=true;}};
        {old}
    }};
    {begin}reference(&copy){end}
    auto actual=[&]()->{kind}{{
        {action}
        {body}
    }};
    {begin}actual(){end}
    if (pending || get_last_error()!=error || copy.eip!=c->eip ||
        std::memcmp(copy.r,c->r,sizeof c->r)) std::abort();
    for(unsigned n=0;n<TLS_SLOTS;++n) if (bitmap[n]!=g_tls_used[n]) std::abort();
    {'return true;' if fast else ''}
'''
        code=code.replace(signature+' {'+new+'}',signature+' {'+paired+'}')
    return code


def track_inputs(startup):
    """Remember the preceding translated instruction at each ECX change."""
    marker='void s3_instruction(X86 *c, uint32_t pc, uint32_t size, uint64_t low, uint64_t high)\n{'
    if startup.count(marker)!=1:
        raise ValueError('unknown guest instruction hook')
    # Correlate only within this Worker, with the unmodified host return.
    # Never export the pointer input, random source or process cookie.
    entry='static void encode_pointer(X86 *c)\n{'
    if startup.count(entry)!=1:
        raise ValueError('unknown guest pointer adapter')
    end=startup.index('\n}',startup.index(entry))
    startup=startup[:end]+'''
    s11_opaque=c->r[R_EAX];
    ++s11_sequence;'''+startup[end:]
    return startup.replace(marker,'''static thread_local uint32_t s11_writer, s11_opaque, s11_sequence;
extern "C" uint32_t s11_ecx_origin(uint32_t ecx){
    return (s11_writer==0xf3c0ad || s11_writer==0xf38d7e || s11_writer==0xf3f25c)
           && ecx==s11_opaque ? s11_sequence : 0;
}
extern "C" uint32_t s11_ecx_writer(){return s11_writer;}
'''+marker+'''
    static thread_local X86 *s11_cpu;
    static thread_local uint32_t s11_previous, s11_ecx;
    if (c!=s11_cpu) s11_writer=0;
    else if (s11_ecx!=c->r[R_ECX]) s11_writer=s11_previous;
    s11_cpu=c;
    s11_ecx=c->r[R_ECX];
    s11_previous=pc;
''')


def compare_policy(old,corrected):
    """Measure the effect of just clearing LastError on a successful read."""
    left,right=verify(old),verify(corrected)
    fields='marker op thread slot value return eip eax ecx edx ebx esp ebp esi edi writer origin prior last'.split()
    changes=Counter()
    affected={}
    mismatches=Counter()
    for a,b in zip(left,right,strict=True):
        x,y=a.split(),b.split()
        thread=x[2]
        seen=affected.setdefault(thread,set())
        if x[1]=='GetValue' and (x[-2]!=x[-1] or y[-1]!='00000000'):
            raise ValueError('unrecognized LastError policy')
        for field,u,v in zip(fields,x,y,strict=True):
            if u==v:continue
            changes[field]+=1
            if field=='ecx' and paired_ecx(x):
                continue
            if field in ('prior','edi') and (u,v) in seen:continue
            if field=='last' and x[-1]==x[-2] and (
                    (x[1]=='GetValue' and y[-1]=='00000000') or
                    (x[1]!='GetValue' and y[-1]==y[-2] and (u,v) in seen)):
                seen.add((u,v))
                continue
            mismatches[field,x[1],x[5],v=='00000000',u==x[-2]]+=1
    print('legacy versus clear-only field differences',changes,flush=True)
    if mismatches:
        for key,n in mismatches.items():print('unexpected policy difference',key,n,flush=True)
        raise ValueError('unexpected TLS policy effect')
    return changes
