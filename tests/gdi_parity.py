"""Compare selected XP memory DC calls and byte layouts across both consumers."""
from pathlib import Path
import sys
from hot_parity import capture

cases=[(w,h,bpp) for w in (1,2,3,4,5,17) for h in (-3,2) for bpp in (24,32)]
driver=r"""
#include <cstdio>
int main(){
    const int cases[][3]={CASES};
    constexpr unsigned bmi=512,out=704;
    for(auto &v:cases){
        memset(arena+bmi,0,40);
        wr32(bmi,40);wr32(bmi+4,v[0]);wr32(bmi+8,v[1]);wr16(bmi+12,1);wr16(bmi+14,v[2]);
        auto dc=call(g_CreateCompatibleDC,{0});
        assert(dc);
        assert(call(g_SetBkMode,{dc,1})==2);
        assert(!call(g_SetTextColor,{dc,42}));
        assert(call(g_SetTextColor,{dc,77})==42);
        auto bitmap=call(create_section,{dc,bmi,0,out,0,0});
        auto bits=rd32(out);
        assert(bitmap && bits && bits%4096==0);
        auto old=call(g_SelectObject,{dc,bitmap});
        assert(old && call(g_SelectObject,{dc,old})==bitmap);
        for(unsigned size:{23,24,83,84}){
            memset(arena+out,0xcc,85);
            auto n=call(g_GetObjectA,{bitmap,size,out});
            if(n){
                assert(rd32(out+20)==bits);
                wr32(out+20,0); // backing addresses are allocator-specific
            }
            printf("%u ",n);
            for(unsigned i=0;i<85;i++)printf("%02x",unsigned(rd8(out+i)));
            puts("");
        }
        assert(call(g_DeleteObject,{bitmap}) && live.empty());
        assert(call(g_DeleteDC,{dc}) && !call(g_DeleteDC,{dc}));
    }
}
"""
for i in range(0,len(cases),8):
    batch=cases[i:i+8]  # The consumer fixture uses a 64 KiB monotonic heap.
    rows=','.join('{%d,%d,%d}'%case for case in batch)
    outputs=capture(Path(sys.argv[1]).resolve(),driver.replace('CASES',rows),
                    Path(__file__).resolve().with_suffix('.mjs'),batch,suite='gdi')
    for j,(native,wasm,js) in enumerate(zip(*(v.splitlines() for v in outputs),strict=True)):
        if not native==wasm==js:
            raise ValueError((batch[j//4],j%4,native,wasm,js))
    assert all(len(v.splitlines())==len(batch)*4 for v in outputs)
print(len(cases)*4,'DIB layouts matched across native, Wasm and JS')
