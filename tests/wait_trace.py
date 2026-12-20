"""Observe private ReMaple kernels at both sides of each guest sync handler."""
from collections import Counter
import re

# Both A and W entry points forward to the same named-object helpers.
HANDLERS={
    'create_event_named':('CreateEvent',4),
    'create_mutex_named':('CreateMutex',3),
    'k_WaitForSingleObject':('WaitForSingleObject',2),
    'k_WaitForMultipleObjects':('WaitForMultipleObjects',4),
}
FIELDS=('thread handle teb tls suspended finished blocked kind count deadline result '
        'error eip eax ecx edx ebx esp ebp esi edi return tick_input').split()

PROBE=r'''
std::mutex s11_wait_lock;
std::vector<std::string> s11_wait_log;
void s11_wait_state(X86 *c, const char *op, unsigned words, unsigned phase,
                    unsigned mode, const std::string &name) {
    GuestThread *t=cur_thread();
    std::string line=std::string("S11_WAIT ")+op+(phase ? " out" : " in");
    auto add=[&](uint32_t v) {
        char field[12];
        std::snprintf(field,sizeof field," %08x",v);
        line+=field;
    };
    add(t->id); add(t->handle); add(t->teb); add(t->tls); add(t->suspend_count);
    add(t->finished); add(t->blocked); add(t->wait_kind); add(t->wait_n);
    add(t->has_deadline); add(t->wait_result); add(get_last_error()); add(c->eip);
    for (unsigned i=0; i<8; ++i) add(c->r[i]);
    add(rd32(c->r[R_ESP]));
    // nmconew saves GetTickCount into [ebp-0x14] then pushes four null
    // arguments. Prove the source independently on each side of the replay.
    bool tick=!phase && !mode && rd32(c->r[R_ESP])==0x104afa7b &&
              s11_tick_valid && s11_tick==c->r[R_EAX] &&
              gm_valid(c->r[R_EBP]-0x14,4) && rd32(c->r[R_EBP]-0x14)==s11_tick;
    add(tick);
    if (!phase) s11_tick_valid=false;
    for (unsigned i=0; i<words; ++i) add(arg(c,i));
    auto object=[&](uint32_t h) {
        add(h);
        HObj *o=handle_any(h);
        add(o!=nullptr);
        if (!o) return;
        add(o->kind); add(o->references); add(o->signalled); add(o->manual_reset);
        add(o->owner_tid); add(o->owner_recursion); add(o->abandoned);
        add(o->count); add(o->max_count); add(o->exit_code);
    };
    if (!mode) {
        add(name.size());
        for (unsigned char ch : name) add(ch);
        if (phase) object(c->r[R_EAX]);
    } else if (mode==1) {
        object(arg(c,0));
    } else {
        uint32_t n=arg(c,0), ptr=arg(c,1);
        if (!n || n>64 || !ptr || !gm_valid(ptr,n*4)) std::abort();
        for (uint32_t i=0; i<n; ++i) object(rd32(ptr+4*i));
    }
    std::lock_guard<std::mutex> guard(s11_wait_lock);
    if (s11_wait_log.size()>=256) std::abort();
    s11_wait_log.push_back(line);
}
'''

def instrument_wait(code):
    clock='void k_GetTickCount(X86 *c) {'
    if code.count(clock)!=1:
        raise ValueError('unknown GetTickCount boundary')
    end=code.index('\n}',code.index(clock))
    code=code[:end]+'''
    s11_tick_valid=rd32(c->r[R_ESP])==0x104afa6a;
    s11_tick=c->r[R_EAX];'''+code[end:]
    code=code.replace(clock,'''static thread_local bool s11_tick_valid;
static thread_local uint32_t s11_tick;
'''+clock)
    anchor='void k_WaitForSingleObject(X86 *c) {'
    if code.count(anchor)!=1:
        raise ValueError('unknown wait declaration')
    code=code.replace(anchor,'void s11_wait_state(X86 *, const char *, unsigned, unsigned, unsigned, const std::string &);\n'+anchor)
    # Wait handlers are in the private namespace. Define the probe there after
    # the scheduler types and helpers, before the first immediate wait.
    anchor='bool sched_satisfy_locked(GuestThread *t) {'
    if code.count(anchor)!=1:
        raise ValueError('unknown scheduler boundary')
    code=code.replace(anchor,PROBE+'\n'+anchor)
    for fn,(op,words) in HANDLERS.items():
        named=fn.startswith('create_')
        extra=', const std::string &name' if named else ''
        signature=f'void {fn}(X86 *c{extra})'
        original,=re.findall('^'+re.escape(signature)+r' \{.*?^\}',code,re.M|re.S)
        mode=0 if named else 1 if words==2 else 2
        def probe(phase):
            arg='name' if named else '{}'
            return f's11_wait_state(c,"{op}",{words},{phase},{mode},{arg});'
        wrapper=f'''{signature} {{
    {probe(0)}
    observed_{fn}(c{', name' if named else ''});
    {probe(1)}
}}'''
        code=code.replace(original,original.replace(fn+'(','observed_'+fn+'(',1)+'\n'+wrapper)
    return code+r'''
extern "C" void s11_report_waits() {
    std::lock_guard<std::mutex> scheduler(g_sched_m);
    std::lock_guard<std::mutex> guard(s11_wait_lock);
    for (const auto &line : s11_wait_log) std::fprintf(stderr,"%s\n",line.c_str());
    for (auto t : threads()) {
        if (!t->blocked || t->wait_kind!=W_OBJECTS) continue;
        std::fprintf(stderr,"S11_WAIT pending %08x %08x %08x %08x %08x %08x",
                     t->id,t->teb,t->tls,t->wait_n,unsigned(t->wait_all),unsigned(t->has_deadline));
        for (unsigned i=0;i<t->wait_n;++i) std::fprintf(stderr," %08x",t->wait_h[i]);
        std::fprintf(stderr,"\n");
    }
}
'''


def flush_waits(code):
    anchor='            s8_report_boundaries(true);'
    if code.count(anchor)!=1:
        raise ValueError('unknown guest report boundary')
    return 'extern "C" void s11_report_waits();\n'+code.replace(anchor,'            s11_report_waits();\n'+anchor)

def object_ids(op,phase,values,size):
    payload=[int(x,16) for x in values[size:]]
    if op.startswith('Create'):
        length=payload[0]
        if length>=len(payload) or any(ch>255 for ch in payload[1:1+length]):
            raise ValueError('invalid wait name')
        payload=payload[1+length:]
        count=int(phase=='out')
    else:
        count=1 if op=='WaitForSingleObject' else int(values[len(FIELDS)],16)
        if not 1<=count<=64:
            raise ValueError('invalid handle count')
    ids=[]
    for _ in range(count):
        if len(payload)<2 or payload[1] not in (0,1):
            raise ValueError('missing handle record')
        ids.append(payload[0])
        width=12 if payload[1] else 2
        if len(payload)<width:
            raise ValueError('truncated object state')
        payload=payload[width:]
    if payload:
        raise ValueError('trailing object state')
    if op=='WaitForSingleObject' and ids[0]!=int(values[len(FIELDS)],16):
        raise ValueError('single wait handle changed')
    if op.startswith('Create') and ids and ids[0]!=int(values[FIELDS.index('eax')],16):
        raise ValueError('observed wrong return handle')
    return ids


def verify(guest):
    expected=Counter()
    for line in guest['counts']:
        match=re.fullmatch(r'S8_API (?i:kernel32\.dll)!(CreateEvent[AW]|CreateMutex[AW]|WaitForSingleObject|WaitForMultipleObjects) (\d+)',line)
        if match:
            expected[match[1].rstrip('AW')]+=int(match[2])
    widths=dict(HANDLERS.values())
    if set(expected)!=set(widths) or not all(expected.values()):
        raise ValueError(("missing guest sync imports",expected))
    records=[]
    stack={}
    actual=Counter()
    for line in guest['waits']:
        marker,op,phase,*values=line.split()
        if marker=='S11_WAIT' and op=='pending':
            tid=phase
            if not stack.get(tid) or len(values)<6:
                raise ValueError(('unexpected suspended wait',tid))
            caller,before,inputs=stack[tid].pop()
            if not caller.startswith('Wait') or values[:2]!=before[2:4]:
                raise ValueError('blocked wait thread mismatch')
            if int(values[2],16)!=len(inputs) or [int(v,16) for v in values[5:]]!=inputs:
                raise ValueError('blocked wait handles changed')
            args=before[len(FIELDS):]
            if int(values[3],16)!=(len(args)==4 and bool(int(args[2],16))) or int(values[4],16)!=(args[-1]!='ffffffff'):
                raise ValueError('blocked wait mode mismatch')
            actual[caller]+=1
            records.append((caller,'pending',[tid,*values]))
            continue
        if (marker!='S11_WAIT' or op not in widths or phase not in ('in','out')
                or not all(re.fullmatch('[0-9a-f]{8}',x) for x in values)):
            raise ValueError('invalid wait observation')
        size=len(FIELDS)+widths[op]
        if len(values)<=size:
            raise ValueError('truncated wait observation')
        ids=object_ids(op,phase,values,size)
        state=dict(zip(FIELDS,values))
        tid=state['thread']
        if phase=='in':
            stack.setdefault(tid,[]).append((op,values,ids))
        else:
            if not stack.get(tid):
                raise ValueError('unpaired wait return')
            caller,before,inputs=stack[tid].pop()
            if op.startswith('Wait') and inputs!=ids:
                raise ValueError('wait changed guest handle array')
            if caller!=op or before[2:4]!=values[2:4] or before[14:FIELDS.index('tick_input')]!=values[14:FIELDS.index('tick_input')] or before[len(FIELDS):size]!=values[len(FIELDS):size]:
                raise ValueError(('wait changed guest frame or thread context',op))
            actual[op]+=1
        records.append((op,phase,values))
    if any(stack.values()) or actual!=expected:
        raise ValueError(('incomplete wait trace',actual,expected))
    return records

def compare_wait_calls(left,right):
    a,b=verify(left),verify(right)
    if len(a)!=len(b):
        raise ValueError('wait trace length changed')
    changes=[]
    for i,((op,phase,x),(other,side,y)) in enumerate(zip(a,b)):
        if (op,phase)!=(other,side):
            raise ValueError(('wait order changed',i,op,other))
        if x!=y:
            diff=[FIELDS[j] if j<len(FIELDS) else 'arguments or object memory'
                  for j,(u,v) in enumerate(zip(x,y)) if u!=v]
            if len(x)!=len(y):diff.append('payload length')
            changes.append((i,op,phase,diff))
    if changes:
        raise ValueError(('wait state changed',changes))
    print('matching wait calls',dict(Counter((op,phase) for op,phase,_ in a if phase!='in')),flush=True)


def compare_wait_replay(reference,candidate,repeat):
    # Preserve raw drift reports even when the caller and source are known.
    observations=[]
    for label,guest in [('candidate',candidate),('control',repeat)]:
        try:
            compare_wait_calls(reference,guest)
            observations.append([])
        except ValueError as error:
            detail=error.args[0]
            if not isinstance(detail,tuple) or detail[0]!='wait state changed':
                raise
            observations.append(detail[1])
            print(label,'raw sync differences',detail[1],flush=True)
    if not any(observations):
        return
    changes,control=observations
    records=verify(reference)
    for i,op,phase,diff in changes+control:
        entry=dict(zip(FIELDS,records[i][2]))
        if ((op,phase,diff)!=('CreateEvent','in',['eax'])
                or entry['return']!='104afa7b' or entry['tick_input']!='00000001'
                or i+1>=len(records) or records[i+1][:2]!=('CreateEvent','out')
                or not int(records[i+1][2][FIELDS.index('eax')],16)):
            raise ValueError(('unexplained wait state changes',observations))
    print('verified GetTickCount inputs at nmconew CreateEventW',len(changes),len(control),flush=True)
    print('matching sync returns and pending waits',dict(Counter((op,phase)
          for op,phase,_ in records if phase!='in')),flush=True)


def resume_fixture(code):
    from pathlib import Path
    # Deliver a signal only after the real guest_block has handed control
    # to the scheduler. Never force the result or bypass sched_expire_locked.
    start='void sched_expire_locked() {'
    hook='void k_CreateEventA(X86 *c) {'
    if code.count(start)!=1 or code.count(hook)!=1:
        raise ValueError('unexpected scheduler fixture boundary')
    code=code.replace(hook,'void s11_resume(X86 *);\n'+hook+'\n    s11_resume(c);')
    fixture=Path(__file__).with_name('wait_resume.inc').read_text()
    return code.replace(start,'''static unsigned s11_resume_mode;
'''+fixture+start+'''
    if (s11_resume_mode) {
        GuestThread *t=cur_thread();
        if (t->blocked && t->wait_kind==W_OBJECTS) {
            const auto mode=s11_resume_mode;
            if (t->wait_n!=((mode==2 || mode==3) ? 2u : 1u) ||
                t->wait_all!=(mode==3) || t->has_deadline!=(mode==4)) std::abort();
            if (mode==4) t->deadline=0;
            if (mode==1 || mode==3) handle_get(t->wait_h[0],H_EVENT)->signalled=true;
            if (mode==2 || mode==3) handle_get(t->wait_h[1],H_EVENT)->signalled=true;
            s11_resume_mode=0;
        }
    }''')


def peer_fixture(code):
    from pathlib import Path
    entry='void k_CreateEventA(X86 *c) {'
    spawn='    return guest_block("wait");'
    body='        result = guest_call(&t->ctx, start, param);'
    anchor='uint32_t sched_wait_objects(const uint32_t *handles_,'
    for marker in (entry,spawn,body,anchor):
        if code.count(marker)!=1:
            raise ValueError('unknown peer fixture boundary '+marker)
    fixture=Path(__file__).with_name('wait_peer.inc').read_text()
    code=code.replace(entry,'void s11_start_peer(X86 *);\n'+entry+'\n    s11_start_peer(c);')
    code=code.replace(anchor,fixture+'\n'+anchor)
    code=code.replace(spawn,'    s11_spawn_if_waiting();\n'+spawn)
    return code.replace(body,'''        if (t->handle==s11_peer.thread && start==0 && param==s11_peer.ready)
            result=s11_worker(t);
        else
    '''+body)


def verify_peer(guest):
    calls=[(op,phase,dict(zip(FIELDS,values))) for op,phase,values in verify(guest)
           if op.startswith('Wait') and phase=='out']
    if len(calls)!=5:
        raise ValueError(('unexpected peer wait count',len(calls)))
    child=calls[0][2]['thread']
    main=calls[2][2]['thread']
    if child==main or [(op,state['thread'],int(state['eax'],16)) for op,_,state in calls]!=[
            ('WaitForSingleObject',child,0),('WaitForSingleObject',child,0),
            ('WaitForSingleObject',main,0),('WaitForSingleObject',child,0),
            ('WaitForMultipleObjects',main,128)]:
        raise ValueError('peer wake, exit or abandonment order changed')
    print('peer handoff, recursive abandonment and thread exit verified',flush=True)
