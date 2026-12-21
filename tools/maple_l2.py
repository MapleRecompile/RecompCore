"""Controlled differential checks for Maple world samples and nonlocal exits."""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import re

if __package__:
    from .maple_contracts import run
else:
    from maple_contracts import run

BASE=Path(__file__).resolve().parents[1]/'docs/baselines'
# The call wrapper evaluates the original expression once, before observing outputs.
CALLS={
    'gdi':{
        'create_section':('CreateDIBSection','v?rd32(out):0,v?live.count(rd32(out)):0'),
        'g_GetObjectA':('GetObjectA','v&&a2?l2bytes(arena+a2,v):0')},
    'sound':{'Buffer_GetCurrentPosition':('IDirectSoundBuffer::GetCurrentPosition','rd32(128),rd32(132)')},
    'input':{'message_wait_plain':('MsgWaitForMultipleObjects','all,mask,waited_all,pumps'),
             'notify':('ImmNotifyIME','context(b)->composing,context(b)->result.size(),ime_messages.size()')},
    'system':{
              'k_GetTickCount':('GetTickCount','ticks,deadline,rd32(256),cadence'),
              'k_Sleep':('Sleep','wait_ms,slices,last_error'),
              'k_WaitForSingleObject':('WaitForSingleObject','waits,last_error')},
    'hot':{'copy_ansi_string':('lstrcpyA','out,l2bytes(arena+out,3)')},
    'network':{'receive':('recv','v==~0u?call(net::get_last_error,{}):0,v!=~0u?l2bytes(arena+buf,v):0')}
}
# Additional boundary checks run in the same private fixture as the real handlers.
MORE={
    'sound':('static void cursor(){',"""
    wr32(128,11);wr32(132,22);
    assert(call(Buffer_GetCurrentPosition,{0,128,132})==DSERR_INVALIDPARAM);
    assert(rd32(128)==11 && rd32(132)==22);
    assert(!call(Buffer_GetCurrentPosition,{1,0,0}));
    assert(rd32(128)==11 && rd32(132)==22);
"""),
    'hot':('memcpy(arena+bytes,"Ab",3);',"""
    const unsigned tail=sizeof arena-1;
    wr8(tail,0xcd);wr32(out,0xcccccccc);
    assert(!call(copy_ansi_string,{0,bytes}));
    assert(!call(copy_ansi_string,{tail,bytes}) && rd8(tail)==0xcd);
    assert(!call(copy_ansi_string,{out,tail}) && rd32(out)==0xcccccccc);
    wr8(bytes,0);assert(call(copy_ansi_string,{out,bytes})==out);
    assert(rd32(out)==0xcccccc00);wr8(bytes,'A');
"""),
    'system':('static void clocks(){',"""
    last_error=93;
    call(k_Sleep,{0});
    assert(!wait_ms && last_error==93 && !slices);
"""),
    'gdi':('assert(bitmap && rd32(out)%4096==0 && live.count(rd32(out)));',"""
    const unsigned bits=rd32(out);
    wr32(out+24,0xabcddcba);
    assert(call(g_GetObjectA,{bitmap,24,out})==24 && rd32(out+20)==bits);
    assert(rd32(out+24)==0xabcddcba && !call(g_GetObjectA,{bitmap,24,bad}));
""")
}
# For longjmp and C++ exception paths observe the landing pad, never synthesize EAX.
LANDINGS={
    'io':[
        ('assert(child.exit_code==57);','ExitThread','child.exit_code'),
        ('assert(call(k_GetExitCodeThread,{h,out}) && rd32(out)==61 && yields==2);','ExitThread','rd32(out)'),
        ('assert(g_exited && published==25 && g_exit_code==25);','ExitProcess','g_exited,published,g_exit_code'),
        ('assert(!crt::closed_handle);','__recomp_crt_thread','crt::callbacks.back(),crt::exit_status,crt::closed_handle,allocated.contains(desc)'),
        ('assert(crt::closed_handle==25 && rd32(crt::errno_address(nullptr)+28)==25);','__recomp_crt_thread','crt::callbacks.back(),crt::exit_status,crt::closed_handle,allocated.contains(desc)')],
    'ui':[
        ('assert(eh::call_handler(&cpu,reg,&d)==1 && !eh::entered && !eh::unwound);','__CxxFrameHandler3','eh::entered,eh::unwound'),
        ('assert(eh::call_handler(&cpu,reg,&d)==1 && !eh::entered && eh::unwound==reg);','__CxxFrameHandler3','eh::entered,eh::unwound'),
        ('assert(eh::dispatched==4096);','__CxxFrameHandler3','eh::dispatched')]
}
SUITES=(*CALLS,'contracts',*LANDINGS)
HEADER=r'''#include <cstdio>
#include <cstdint>
static unsigned l2bytes(const unsigned char *p,unsigned n){
    unsigned h=2166136261u;
    for(unsigned i=0;i<n;i++) h=(h^p[i])*16777619u;
    return h;
}
template<class... T> static void l2out(const char *name,T... fields){
    std::printf("L2 %s",name);
    (std::printf(" %u",unsigned(fields)),...);
    std::puts("");
}
'''


def digest(data):
    return hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest()


class Observer:
    def __init__(self):
        self.traces={}
        self.probes={}

    def instrument(self,suite,source):
        if suite in MORE:
            marker,checks=MORE[suite]
            if source.count(marker)!=1:raise ValueError('changed fixture '+suite)
            source=source.replace(marker,marker+checks)
        for handler,(api,extra) in CALLS.get(suite,{}).items():
            def wrap(match):
                expr=match[0]
                fields=extra.replace('a2',match[1].split(',')[-1])
                return '([&](){auto v='+expr+';l2out("'+api+'",v,'+fields+');return v;}())'
            source,n=re.subn(r'\bcall\('+handler+r',\{([^{}]*)\}\)',wrap,source)
            if not n:raise ValueError('missing handler '+handler)
        if suite=='system':
            # The cookie is independently generated by each process. Check the
            # exact encoding locally and compare only the decoded test inputs.
            marker='assert(call(decode_pointer,{encoded})==x);'
            if source.count(marker)!=1:raise ValueError('changed pointer fixture')
            source=source.replace(marker,'auto decoded=call(decode_pointer,{encoded});'
                                  'assert(decoded==x);l2out("EncodePointer",x,decoded);')
        if suite=='contracts':
            marker='u_GetKeyState(c);'
            if source.count(marker)!=3:raise ValueError('changed key fixture')
            source=source.replace(marker,marker+'l2out("GetKeyState",c->args[0],c->result);')
        for marker,api,fields in LANDINGS.get(suite,[]):
            if source.count(marker)!=1:raise ValueError('missing landing '+marker)
            source=source.replace(marker,marker+'l2out("'+api+'",'+fields+');')
        probe=HEADER+source
        self.probes[suite]=digest(probe)
        return probe

    def record(self,suite,kind,output):
        events=[]
        for line in output.splitlines():
            if line.startswith(b'L2 '):
                _,name,*values=line.decode().split()
                events.append((name,list(map(int,values))))
        if not events:raise ValueError('no observations '+suite)
        if kind=='./native':
            self.traces[suite]=events
        elif self.traces[suite]!=events:
            raise ValueError('native/Wasm contract difference '+suite)


def capture(project):
    contracts=json.loads((BASE/'maple-contracts.json').read_text())
    observer=Observer()
    report={}
    for suite in (*SUITES,'wait'):
        hashes=run(project,suite,observer=observer if suite!='wait' else None)
        if hashes!=contracts[suite]:raise ValueError('stale contract '+suite)
        if suite=='wait':continue
        grouped=defaultdict(list)
        for name,values in observer.traces[suite]:grouped[name].append(values)
        for name,values in grouped.items():
            if name in report:raise ValueError('duplicate observation '+name)
            report[name]=dict(suite=suite,kind='transfer' if suite in LANDINGS else 'controlled',
                              cases=len(values),trace=digest(values))
    if len(report)!=16:raise ValueError('missing Maple coverage')
    return dict(interfaces=report,probes=observer.probes,
                contracts={s:digest(contracts[s]) for s in (*SUITES,'wait')})


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project',type=Path)
    parser.add_argument('--write',action='store_true')
    args=parser.parse_args()
    data=capture(args.project.resolve())
    path=BASE/'maple-l2.json'
    if args.write:path.write_text(json.dumps(data,sort_keys=True,indent=2)+'\n')
    elif json.loads(path.read_text())!=data:raise ValueError('changed L2 probes')
    print(len(data['interfaces']),'interfaces',sum(r['cases'] for r in data['interfaces'].values()),'matched observations')
