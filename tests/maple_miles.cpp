// Compile only reached functions from the consumer's generated source. All
// instruction bytes are checked against the relocated, hash-locked PE images.
#define GUEST_SIZE 0x1000000u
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

static constexpr U base=0xf00000,sp=0x20000,ret=0x30000,teb=0x40000;
static constexpr U sample=0x50000,clip=0x60000,release=0x70000;
static constexpr U allocate=release+4,driver=0x80000,voice=0x90000;
static U steps,frees,opened,playing,position;
static bool available,can_allocate;
void s3_instruction(X86*,U pc,U n,uint64_t low,uint64_t high){
    assert(++steps<20000&&n<=15&&pc>=base&&pc+n<=base+image_size);
    for(U i=0;i<n;i++)assert(rd8(pc+i)==uint8_t((i<8?low:high)>>(8*(i%8))));
}
void s3_verify_return(X86 *c,U pc){assert(c->eip==pc);}
void recomp_backedge_poll(){}
void recomp_jump(X86*,U pc){fprintf(stderr,"jump %x\n",pc);std::abort();}
void recomp_call(X86 *c,U pc){
    for(auto block:blocks)if(pc==block.pc)return block.fn(c);
    // Substitute only the lower-level driver, type detection and allocator.
    // The Quick API, object list, state and cached attributes run as guest code.
    auto a=[&](U i){return arg(c,i);};
    U result=0,n=1;
    switch(pc){
    case allocate:assert(a(0)==72);result=can_allocate?sample:0;break;
    case release:assert(a(0)==sample&&!playing);++frees;break;
    case 0xf128c0:n=0;result=1;break;
    case 0xf12a40:n=0;assert(!opened);break;
    case 0xf13f60:
        n=4;assert(a(0)==44100&&a(1)==8&&a(2)==1&&!a(3)&&!opened);
        if(available)result=opened=driver;
        break;
    case 0xf14160:assert(opened&&a(0)==opened&&!playing);opened=0;break;
    case 0xf1d320:n=3;assert(a(0)==clip&&!a(1)&&a(2)==64);result=1;break;
    case 0xf147f0:assert(opened&&a(0)==opened);result=voice;break;
    case 0xf14a10:n=3;assert(a(0)==voice&&a(1)==clip&&a(2)==0xffffffff);result=1;break;
    case 0xf17b30:n=3;assert(a(0)==voice&&!a(1)&&a(2)==sample);break;
    case 0xf17980:n=2;assert(a(0)==voice&&a(1)==0xf049e0);break;
    case 0xf15e70:n=3;assert(a(0)==voice&&a(1)==0x3f000000&&a(2)==0x3e800000);break;
    case 0xf163f0:n=3;assert(a(0)==voice&&a(1)==rd32(sample+36)&&a(2)==rd32(sample+40));break;
    case 0xf16560:n=2;assert(a(0)==voice&&a(1)==1);break;
    case 0xf15260:assert(a(0)==voice&&!playing);playing=voice;break;
    case 0xf1cb80:n=2;assert(playing&&a(0)==voice);position=a(1);break;
    case 0xf1cb00:{
        n=3;assert(playing&&a(0)==voice&&bool(a(1))!=bool(a(2)));
        U out=a(1)?a(1):a(2);assert(out<sp&&out>sp-256);
        wr32(out,a(1)?1234:position);break;
    }
    case 0xf15420:assert(playing&&a(0)==voice);playing=0;break;
    default:fprintf(stderr,"call %x at %x\n",pc,rd32(c->r[4]));std::abort();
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
    assert(cpu.eip==ret&&cpu.r[R_ESP]==top&&rd32(top)==0xfacefeed);
    assert(rd32(teb)==0xffffffff&&!rd16(0xf8e670)&&!rd32(0xf8e600));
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
    TEST(quick_play);TEST(quick_shutdown);TEST(set_redist_directory);TEST(quick_startup);
    TEST(quick_status);TEST(quick_ms_position);TEST(quick_set_ms_position);TEST(quick_unload);
    TEST(quick_load_mem);TEST(quick_halt);TEST(quick_set_volume);TEST(quick_ms_length);
    assert(!quick_startup_test({0,0,44100,8,1}));
    assert(!quick_load_mem_test({0,64}));
    assert(!quick_play_test({0,1})&&!quick_play_test({sample,1}));
    assert(quick_status_test({0})==1);
    for(U state:{1,2,3,4}){
        wr32(sample+16,state);assert(quick_status_test({sample})==state);
    }
    wr32(sample+16,2);
    assert(!quick_ms_length_test({0})&&!quick_ms_length_test({sample}));
    assert(!quick_ms_position_test({0}));
    quick_set_ms_position_test({0,42});
    for(U ms:{0u,735u,0xffffffffu}){
        quick_set_ms_position_test({sample,ms});
        assert(rd32(sample+60)==ms&&quick_ms_position_test({sample})==ms);
    }
    quick_set_volume_test({0,0,0});
    quick_set_volume_test({sample,0x3f000000,0x3e800000});
    assert(rd32(sample+28)==0x3f000000&&rd32(sample+32)==0x3e800000);
    quick_halt_test({0});
    wr32(sample+12,0x1234);quick_halt_test({sample});assert(!rd32(sample+12));
    quick_unload_test({0});
    quick_shutdown_test({});
    assert(!quick_startup_test({1,0,44100,8,1})&&!rd32(0xf8e624));
    available=true;
    assert(quick_startup_test({1,0,44100,8,1})==1&&opened==driver);
    assert(!quick_startup_test({1,0,44100,8,1}));
    wr32(0xf68160,allocate);wr32(0xf68164,release);
    assert(!quick_load_mem_test({clip,64})&&!rd32(0xf8e620));
    can_allocate=true;
    wr32(clip,0x12345678);memset(g_mem+sample,0xcc,72);
    assert(quick_load_mem_test({clip,64})==sample);
    assert(rd32(0xf8e620)==sample&&rd32(sample+68)==1&&quick_status_test({sample})==2);
    assert(quick_play_test({sample,1})==1&&playing&&quick_status_test({sample})==3);
    quick_set_volume_test({sample,0x3f000000,0x3e800000});
    quick_set_ms_position_test({sample,310});
    assert(position==310&&quick_ms_position_test({sample})==310&&quick_ms_length_test({sample})==1234);
    quick_halt_test({sample});assert(!playing&&!rd32(sample+12));
    quick_unload_test({sample});
    assert(frees==1&&!rd32(sample)&&!rd32(0xf8e620)&&rd32(clip)==0x12345678);
    assert(quick_load_mem_test({clip,64})==sample&&quick_play_test({sample,1})==1);
    quick_shutdown_test({});
    assert(!opened&&!playing&&!rd32(0xf8e624)&&!rd32(0xf8e620)&&frees==2);
    auto path=[&](const char *input,const char *expected){
        if(input)strcpy((char*)g_mem+clip,input);
        U p=set_redist_directory_test({input?clip:0});
        assert(p==0xf8e698&&!strcmp((char*)g_mem+p,expected));
    };
    path("audio","audio/");path("dir/","dir/");path("C:","C:");path(".","");path("", "");path(nullptr,"");
    for(auto test:{quick_play_test,quick_shutdown_test,set_redist_directory_test,quick_startup_test,
                   quick_status_test,quick_ms_position_test,quick_set_ms_position_test,quick_unload_test,
                   quick_load_mem_test,quick_halt_test,quick_set_volume_test,quick_ms_length_test})test.report();
    free(g_mem);
}
extern "C" int recomp_rep_bulk(X86*,U,int){return 0;}
