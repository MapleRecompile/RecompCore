"""Compare output memory, error and return values for common XP conversions."""
from pathlib import Path
import sys
from hot_parity import capture

# direction, page, flags, source count, destination capacity, replacement, report use
cases=[]
for cp in (0,1252,437,850):
    for capacity in (0,255,256):
        cases.append((0,cp,0,256,capacity,0,0))
        cases.append((1,cp,0,256,capacity,0,0))
    for count in (-1,0,1,3):
        cases.append((0,cp,8,count,3,0,0))
        cases.append((1,cp,0x400,count,3,0,1))
    for capacity in (0,1,2,3):
        cases.append((1,cp,0x400,3,capacity,1,1))
driver=r"""
#include <cstdio>
int main(){
    const int cases[][7]={CASES};
    for(const auto &r:cases){
        memset(arena,0xcc,sizeof arena);
        unsigned cp=r[1],flags=r[2],size=r[3],limit=r[4],def=r[5]?900:0,used=r[6]?904:0;
        for(unsigned i=0;i<256;i++)wr8(1024+i,i);
        assert(call(multi_to_wide,{cp,0,1024,256,1536,256})==256);
        if(size!=256){
            memcpy(arena+1024,"Ab",3);
            wr16(1536,'A');wr16(1538,def?0x4e2d:'b');wr16(1540,0);
        }
        wr8(900,'!');
        last_error=77;
        unsigned out=limit?2200:0;
        const auto result=r[0]?call(wide_to_multi,{cp,flags,1536,size,out,limit,def,used})
                              :call(multi_to_wide,{cp,flags,1024,size,out,limit});
        printf("%u %u %u ",result,last_error,rd32(904));
        for(int i=2199;i<=2712;i++)printf("%02x",unsigned(rd8(i)));
        puts("");
    }
}
"""
rows=','.join('{'+','.join(map(str,r))+'}' for r in cases)
outputs=capture(Path(sys.argv[1]).resolve(),driver.replace('CASES',rows),
                Path(__file__).resolve().with_suffix('.mjs'),cases)
for case,native,wasm,js in zip(cases,*(v.splitlines() for v in outputs),strict=True):
    if not native==wasm==js:
        raise ValueError((case,native[:48],wasm[:48],js[:48]))
print(len(cases),'code page cases matched across native, Wasm and JS')
