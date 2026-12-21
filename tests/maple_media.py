"""Replay the audio and fourth-job worlds on both sides of the file/registry switch."""
from collections import defaultdict
from pathlib import Path
import json
import sys
import tempfile

import maple_browser
from maple_files_browser import compile_pair, once, root
from tools.maple_calls import ROUTES, digest, summarize
from tools.maple_stacks import summarize as check
from recompcore.candidate import replay_frames


def probe(code):
    point='struct S11Counts {'
    code=once(code,point,"""struct MediaSample {
    uint32_t idx,thread,pop,result,error,order,bytes;
    uint64_t hash;
};
static MediaSample s11_media[4096];
static std::atomic<unsigned> s11_next{0};
"""+point)
    point='        ++slot.returned;'
    code=once(code,point,point+'\n'+Path(__file__).with_suffix('.inc').read_text())
    point='            const auto &audit=s11_slots[&slot-tramps().data()];'
    return once(code,point,point+r"""
            for(unsigned j=0;j<s11_next.load();++j){
                auto &m=s11_media[j];
                if(m.idx==unsigned(&slot-tramps().data()))
                    std::fprintf(stderr,"S11_STACK SAMPLE %s %u %u %u %u %u %u %llu\n",
                        slot.desc.c_str(),m.order,m.thread,m.pop,m.result,m.error,m.bytes,
                        (unsigned long long)m.hash);
            }""")


def collect(lines,sha):
    counts=[s for s in lines if not s.startswith('S11_STACK ')]
    summary=summarize(counts)
    stacks=[s for s in lines if s.startswith('S11_STACK ') and not s.startswith('S11_STACK SAMPLE ')]
    slots=check(dict(counts=counts,stacks=stacks,reference=sha,wasm=sha))['slots']
    samples=defaultdict(list)
    for line in lines:
        if line.startswith('S11_STACK SAMPLE '):
            _,_,name,*fields=line.split()
            samples[name].append(list(map(int,fields)))
    for name,(_,_,returns,pop) in slots.items():
        if len(samples[name])<min(4,returns) or any(r[2]!=pop or len(r)!=7 for r in samples[name]):
            raise ValueError(('missing samples',name,returns,len(samples[name])))
    return dict(slots=slots,samples=samples,total=summary['total'])


def run(project,output):
    sys.path.insert(0,str(project/'tools/s6'))
    from core_scene import run as replay
    with tempfile.TemporaryDirectory(prefix='core-media-') as private:
        build=Path(private)
        objects=compile_pair(project,build,probe)
        maple_browser.compare(project,build,objects,reference_dir=build/'control',replay_clock=True,stack=True)
        for variant,folder in [('control',build/'reference'),('current',build)]:
            sha=digest(folder/'v083-startup.wasm')
            for scene in ROUTES:
                reports={}
                def observe(mode,lines):
                    reports[mode]=collect(lines,sha)
                    print(variant,scene,mode,len(reports[mode]['slots']),flush=True)
                rows=replay(folder,scene,0,sha,observe_calls=observe)
                replay_frames(rows,scene,0,sha,'v083-startup.wasm',ROUTES[scene].split())
                if digest(folder/'v083-startup.wasm')!=sha or set(reports)!={'cold','warm'}:
                    raise ValueError('invalid media pair')
                for mode,report in reports.items():
                    report['frames']={r['state']:r['hash'] for r in rows if r['mode']==mode}
                with (output/(variant+'-'+scene+'.json')).open('x') as f:
                    json.dump(dict(wasm=sha,reports=reports),f)


if __name__=='__main__':
    run(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve())
