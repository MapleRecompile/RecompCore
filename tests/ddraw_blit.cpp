#include "ddraw_blit.hpp"
#include <cassert>
using namespace guest_ddraw;
struct Memory {
    unsigned char bytes[2048]{};
    U cursor=8;
    U alloc(U n){U p=cursor;cursor+=n;assert(cursor<=sizeof bytes);return p;}
    void free(U){}
    unsigned char *ptr(U p,U n){assert(p+n<=sizeof bytes);return bytes+p;}
};
int main(){
    Memory mem;
    Surfaces surfaces(mem);
    Blitter<Memory> b{surfaces};
    auto a=surfaces.create(4,3,2,Format::rgb565);
    auto back=surfaces.create(4,3,2,Format::rgb565);
    auto indexed=surfaces.create(4,3,2,Format::index8);
    auto pixel=[&](U x,U y){
        uint16_t p;std::memcpy(&p,b.row(*surfaces.get(a),y)+x*2,2);return p;
    };
    Rect all{0,0,3,2};
    assert(!b.fill(a,all,1)&&!b.fill(back,all,2));
    assert(!b.fill(back,{1,0,2,1},0xc3ab));
    assert(!b.copy(a,-1,0,back,all,2));
    assert(pixel(0,0)==0xc3ab&&pixel(1,0)==1&&pixel(0,1)==1);
    assert(!b.copy(a,1,0,a,all)&&pixel(1,0)==0xc3ab&&pixel(2,0)==1);
    assert(!b.copy(a,0,1,a,all)&&pixel(0,1)==0xc3ab);
    assert(!b.flip(a,back)&&pixel(0,0)==2);
    assert(b.copy(indexed,0,0,a,all)==unsupported);
    assert(b.copy(a,0,0,indexed,all)==unsupported);
    assert(!b.fill(indexed,all,7));
    Blitter<Memory>::Palette palette{};
    for(int value:{0xf800,0x07e0}){
        palette[7]=value;
        assert(!b.copy(a,0,0,indexed,all,-1,&palette)&&pixel(2,1)==value);
    }
    U desc[27]={108};
    assert(!surfaces.lock(a,all,desc));
    assert(b.flip(a,back)==busy&&b.copy(back,0,0,a,all)==busy&&b.fill(a,all,1)==busy);
    assert(!surfaces.unlock(a,0));
}
