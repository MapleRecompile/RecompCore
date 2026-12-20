// Compile only reached functions from the consumer's generated source. All
// instruction bytes are checked against the relocated, hash-locked PE images.
#define GUEST_SIZE 0x10a00000u
#include "startup.hpp"
#include "imports.h"
#include <cassert>
#include <cstdlib>
#include <cstring>
#include <initializer_list>

using U=uint32_t;
uint8_t *g_mem;
U g_watch_len,g_watch_base,g_dirty_count;
RecompDirty g_dirty[RECOMP_DIRTY_SLOTS];
void recomp_watch_hit(U,U,uint64_t){assert(false);}
const int recomp_resumable_stacks=1;
void recomp_callback_return(X86*){assert(false);}
struct Block {U pc;void (*fn)(X86*);};
#include "guest.inc"

constexpr U base=0x10900000,state=0x1096e080,sp=0x20000,ret=0x30000,teb=0x40000;
constexpr U device=0x50000,renderer=0x51000,movie=0x52000,view=0x53000,path=0x54000;
static U steps,frame,paused,draws,advanced,ended,released,loads,x,y;
static bool available,ready;
void s3_instruction(X86*,U pc,U n,uint64_t low,uint64_t high){
    assert(++steps<20000&&n<=15&&pc>=base&&pc+n<=base+image_size);
    for(U i=0;i<n;i++)assert(rd8(pc+i)==uint8_t((i<8?low:high)>>(8*(i%8))));
}
void s3_verify_return(X86 *c,U pc){assert(c->eip==pc);}
void recomp_backedge_poll(){}
void recomp_jump(X86*,U){std::abort();}
void recomp_call(X86 *c,U pc){
    for(auto block:blocks)if(pc==block.pc)return block.fn(c);
    auto a=[&](U i){return arg(c,i);};
    U result=0,n=0;
    if(pc>=view&&pc<view+256)assert(c->r[R_ECX]==view);
    switch(pc){
    case 0x10934f70:assert(a(0)==rd32(device));result=renderer;break;
    case 0x10931980:assert(a(0)==path);++loads;result=available?movie:0;break;
    case 0x10926980:
        assert(a(0)==path&&!a(5)&&!a(6)&&a(7)==view);
        for(U i=1;i<=4;i++)assert(a(i)<sp&&a(i)>=sp-128);
        assert(!rd32(a(1))&&rd32(a(4))==0x41f00000);wr32(a(1),1);break;
    case renderer:assert(c->r[R_ECX]==renderer&&!a(0));n=1;++released;break;
    case movie+0x40:assert(c->r[R_ECX]==movie);result=ready?view:0;break;
    case movie+0x38:assert(c->r[R_ECX]==movie);result=8;break;
    case view+0x24:result=frame;break;
    case view+0x54:assert(a(0)==x&&a(1)==y&&a(2)==240&&a(3)==180);n=4;break;
    case view+0x70:paused=a(0);n=1;break;
    case view+0x30:assert(a(0)==0x3c23d70a);++advanced;n=1;break;
    case view+0x3c:++draws;break;
    case view+0x44:result=1;break;
    case view+0x34:assert(a(0)==frame+1);++frame;n=1;break;
    case view+0x40:assert(!a(0));n=1;break;
    case view+0x2c:++ended;break;
    default:fprintf(stderr,"unknown %x at %x\n",pc,rd32(c->r[4]));std::abort();
    }
    set_eax(c,result);c->eip=rd32(c->r[4]);c->r[4]+=4+4*n;
}
static U invoke(U pc,std::initializer_list<U> args){
    X86 cpu{};
    cpu.fs_base=teb;wr32(teb,0xffffffff);wr32(teb+24,teb);
    cpu.r[R_ESP]=sp;wr32(sp,ret);
    for(int i:{3,5,6,7})cpu.r[i]=0xabc0+i;
    U top=sp+4;
    for(U a:args){wr32(top,a);top+=4;}
    wr32(top,0xfacefeed);
    recomp_call(&cpu,pc);
    assert(cpu.eip==ret&&cpu.r[R_ESP]==sp+4&&rd32(top)==0xfacefeed);
    assert(rd32(teb)==0xffffffff);
    for(int i:{3,5,6,7})assert(cpu.r[i]==0xabc0u+i);
    return cpu.r[R_EAX];
}
struct Case {
    const char *name;U pc,count=0,total=0;
    U operator()(std::initializer_list<U> args){
        U start=steps,result=invoke(pc,args);
        ++count;total+=steps-start;return result;
    }
    void report()const{printf("%s %u %u\n",name,count,total);}
};
#define TEST(name) Case name##_test{#name,name}
int main(){
    g_mem=(uint8_t*)calloc(GUEST_SIZE,1);assert(g_mem);
    auto f=fopen("images.bin","rb");assert(f);
    assert(fread(g_mem+base,1,image_size,f)==image_size&&fgetc(f)==EOF);
    fclose(f);
    TEST(InitializeFlashbyDevice);TEST(LoadMediaFile);TEST(RenderFlash);TEST(ReleaseFlash);TEST(IsRenderFlash);
    for(U p:{renderer,movie,view}){
        wr32(p,p+256);
        for(U i=0;i<256;i+=4)wr32(p+256+i,p+i);
    }
    wr32(device,0x12345678);
    assert(!InitializeFlashbyDevice_test({device}));
    assert(rd32(state+20)==rd32(device)&&rd32(state+4)==renderer&&rd32(0x10972f88)==renderer);
    assert(rd32(0x10972d10)==0x109010a0&&rd32(0x10972f84)==0x10901080&&!rd8(0x1096e5f0));
    assert(!IsRenderFlash_test({}));
    strcpy((char*)g_mem+path,"local.swf");
    assert(LoadMediaFile_test({0})==1&&!loads);
    assert(LoadMediaFile_test({path})==1&&loads==1);
    available=true;
    assert(LoadMediaFile_test({path})==1&&loads==2);
    ready=true;
    assert(!LoadMediaFile_test({path})&&loads==3&&rd32(0x10972d08)==view);
    wr8(state+40,1);
    assert(!RenderFlash_test({0,0,5})&&!draws);
    wr8(state+40,0);
    for(U v:{0xffffffffu,561u})assert(!RenderFlash_test({v,0,6})&&!draws);
    assert(!RenderFlash_test({0,421,6})&&!draws);
    x=560;y=420;
    assert(!RenderFlash_test({x,y,10})&&draws==1&&!advanced&&paused==1&&IsRenderFlash_test({})==1);
    assert(!RenderFlash_test({x,y,20})&&draws==2&&!advanced);
    assert(!RenderFlash_test({x,y,21})&&draws==3&&advanced==1&&frame==3&&rd32(state+44)==3);
    frame=7;
    assert(!RenderFlash_test({561,y,22})&&ended==1&&!paused&&!IsRenderFlash_test({}));
    assert(!ReleaseFlash_test({})&&released==1);
    for(auto test:{InitializeFlashbyDevice_test,LoadMediaFile_test,RenderFlash_test,ReleaseFlash_test,
                   IsRenderFlash_test})test.report();
    free(g_mem);
}
