"""Instrument actual Maple guest calls in disposable world builds."""
from pathlib import Path
import sys
from unittest.mock import patch
import maple_media
from maple_stack import once
from tools.maple_l2 import BASE
from tools.maple_stacks import key, summarize
from tools.maple_calls import summarize as counts
import json

TARGETS=set(json.loads((BASE/'maple-l2.json').read_text())['interfaces'])|{'RegCloseKey'}
EXTRA={'IDirectSound8::CreateSoundBuffer','IDirectSound::CreateSoundBuffer'}


def probe(code):
    names=' || '.join('api=="'+name+'"' for name in sorted(TARGETS|EXTRA))
    hook=Path(__file__).with_suffix('.inc').read_text()+'''
static unsigned char l2_watch[TRAMP_MAX];
static bool l2_active(unsigned idx){
    if(!l2_watch[idx]){
        const auto &api=tramps()[idx].name;
        l2_watch[idx]=('''+names+''')?2:1;
    }
    return l2_watch[idx]==2;
}
'''
    code=once(code,'struct S11Counts {',hook+'struct S11Counts {')
    code=once(code,'struct S11Frame {','struct S11Frame {\n    uint32_t before_error=0;')
    code=once(code,'        ++s11_slots[idx].entered;', '''        ++s11_slots[idx].entered;
        if(l2_active(idx))before_error=get_last_error();''')
    code=once(code,'        ++slot.returned;', '''        ++slot.returned;
        if(l2_active(idx))l2_check(idx,sp,c->r[R_EAX],before_error);''')
    point='            const auto &audit=s11_slots[&slot-tramps().data()];'
    return once(code,point,point+r"""
            if(l2_active(&slot-tramps().data())){
                const auto &x=l2_state[&slot-tramps().data()];
                std::fprintf(stderr,"S11_STACK L2 %s %u %u %u %u %u %u\n",slot.desc.c_str(),
                    x.verified,x.invalid,x.unknown,x.changed_error,x.zero_key,x.layout);
            }""")


def collect(lines,sha):
    calls=[s for s in lines if not s.startswith('S11_STACK ')]
    stacks=[s for s in lines if s.startswith('S11_STACK ') and not s.startswith('S11_STACK L2 ')]
    slots=summarize(dict(counts=calls,stacks=stacks,reference=sha,wasm=sha))['slots']
    results={}
    for line in lines:
        if not line.startswith('S11_STACK L2 '):continue
        _,_,name,*fields=line.split()
        api=key(name)[1]
        if api not in TARGETS:continue
        if api in results:raise ValueError('duplicate L2 sample '+api)
        row=list(map(int,fields))
        if sum(row[:3])!=slots[name][2]:raise ValueError('missing checks '+name)
        results[api]=slots[name][1:3]+row
    if results.keys()!=TARGETS:raise ValueError(TARGETS-results.keys())
    return dict(slots=slots,observations=results,total=counts(calls)['total'])


if __name__=='__main__':
    with patch.object(maple_media,'probe',probe),patch.object(maple_media,'collect',collect):
        maple_media.run(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve())
