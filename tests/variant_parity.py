"""Compare ReMaple's native/Wasm VARIANT handlers with the shared guest byte implementation."""
import json
from pathlib import Path
import os
import subprocess
import sys
import tempfile

root=Path(__file__).resolve().parents[1]
project=Path(sys.argv[1]).resolve()
tools=project/'tools/s8'
env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1',EMCC_CORES='1',BINARYEN_CORES='1')
# Each case writes a source variant at 128 and a preexisting integer destination
# at 144. A referent at 200 can itself be another variant. Capture all 16 bytes.
cases=[]
for vt in (2,3,4,5,6,7,10,11,16,17,18,19,20,21,22,23):
    cases.extend([(vt,0x12345678,0xabcdef12,False),(vt|0x4000,200,0,False),
                  (vt|0x4000,200,0,True)])
for vt in (9,13):
    cases.extend([(vt,0,0,False),(vt,800,0,False),(vt|0x4000,200,0,False),(vt|0x4000,200,0,True)])
cases.extend([(0,0,0,False),(1,0,0,True),(0x4003,152,0,True),(0x4003,8191,0,True),
              (0x400c,128,0,True),(0x400c,200,0,True),(8,0,0,False),(8,304,0,False),(8,404,0,False),(8,504,0,False),(8,604,0,False),
              (0x4008,200,0,True),(8,8191,0,False)])

driver=r"""
#include <cstdio>
int main(){
    const uint32_t cases[][4]={CASES};
    for(const auto &r:cases){
        memset(arena,0,sizeof arena);
        assert(live.empty());cursor=1024;
        wr16(128,r[0]);wr32(136,r[1]);wr32(140,r[2]);
        wr16(144,3);wr32(152,4);
        wr32(200,0x10203040);wr32(204,0x90807060);
        if(r[0]==0x400c){wr16(200,3);wr32(208,77);}
        if(r[0]==0x4008)wr32(200,304);
        refs=1;wr32(800,820);wr32(824,1);wr32(828,2);
        if(r[0]==0x4009 || r[0]==0x400d)wr32(200,800);
        live[300]=12;live[500]=6;live[600]=8;wr32(600,2);wr16(606,1);wr32(500,4);
        wr32(300,6);wr16(304,65);wr16(308,66);
        X86 c{};c.r[R_ESP]=64;wr32(64,0x402000);wr32(68,144);wr32(72,128);
        for(int i:{3,5,6,7})c.r[i]=i+100;
        (r[3]?o_VariantCopyInd:o_VariantCopy)(&c);
        assert(c.r[R_ESP]==64 && rd32(64)==0x402000);
        for(int i:{3,5,6,7})assert(c.r[i]==i+100);
        printf("%u %u %u",c.r[R_EAX],unsigned(live.size()),refs);
        for(int p:{128,144,1024})for(int j=0;j<16;++j)printf(" %u",unsigned(arena[p+j]));
        puts("");
        assert(!call(o_VariantClear,{144}) && refs==1);
        assert(live.erase(300)==1 && live.erase(500)==1 && live.erase(600)==1 && live.empty());
    }
}
"""
with tempfile.TemporaryDirectory(prefix='rc-variants-') as tmp:
    work=Path(tmp)
    env['TMPDIR']=tmp
    bodies=subprocess.check_output([sys.executable,'-B',tools/'contract_sources.py','--hot'],cwd=project,env=env)
    (work/'hot-bodies.inc').write_bytes(bodies)
    prefix,mark,_=(tools/'hot.test.cpp').read_text().partition('int main(){')
    if not mark:
        raise ValueError('missing guest arena harness')
    rows=','.join('{%du,%du,%du,%d}'%case for case in cases)
    (work/'driver.cpp').write_text(prefix+driver.replace('CASES',rows))
    opts=['-std=c++20','-UNDEBUG','-iquote',tools]
    for path in ('backends','tools/bin/s3/gen','tools/vendor/recomp-kit/runtime','tools/vendor/recomp-kit','runtime','platforms/wasm'):
        opts.extend(['-I',project/path])
    def run(*args,stdin=None):
        return subprocess.check_output(args,cwd=work,env=env,input=stdin,timeout=120)
    run('c++',*opts,'driver.cpp','-o','native')
    native=run('./native')
    run('em++',*opts,'driver.cpp','-fwasm-exceptions','-sENVIRONMENT=node','-o','guest.js')
    wasm=run('node','guest.js')
    js=run('node',root/'tests/variant_parity.mjs',stdin=json.dumps(cases).encode())
    for i,(expected,a,b) in enumerate(zip(native.splitlines(),wasm.splitlines(),js.splitlines(),strict=True)):
        if not expected==a==b:
            raise ValueError((cases[i],expected,a,b))
    assert len(native.splitlines())==len(cases)
    print(len(cases),'VARIANT cases matched across native, Wasm and JS')
