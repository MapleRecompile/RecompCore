// Compile only reached functions from the consumer's generated source. All
// instruction bytes are checked against the relocated, hash-locked PE images.
#define GUEST_SIZE 0x10220000u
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

constexpr U base=0x10200000,sp=0x20000,ret=0x30000,teb=0x40000;
constexpr U pool=0x50000,filter=0x51000,stream=0x52000,buffer=0x60000;
static U steps,active,level,finished;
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
    // Replace only zlib initialization and end. No data is compressed.
    assert(a(0)==filter+16);
    switch(pc){
    case 0x10204370:
        assert(!active&&a(1)==level&&a(2)==8&&a(3)==15&&a(4)==8&&!a(5));
        assert(a(6)==0x102101e4&&a(7)==56);
        active=8;break;
    case 0x10207480:
        assert(!active&&a(1)==15&&a(2)==0x102101e4&&a(3)==56);
        active=16;break;
    case 0x10204b10:case 0x10207430:
        assert(active==(pc==0x10204b10?8:16)&&rd32(filter+72)==1);
        active=0;++finished;break;
    default:fprintf(stderr,"unknown %x at %x\n",pc,rd32(c->r[4]));std::abort();
    }
    set_eax(c,0);c->eip=rd32(c->r[4]);c->r[4]+=4;
}
extern "C" int recomp_rep_bulk(X86*,U,int){return 0;}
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
    TEST(deflator);TEST(inflator);TEST(close_filter);
    wr32(0x10212544,0x10208f40); // translated single-processor lock
    wr32(0x10216fe8,filter);wr32(filter-4,128);wr32(filter+128,0xfacefeed);
    wr32(0x10217010,pool);wr32(pool+20,buffer);wr32(stream,0x1234);
    auto close_one=[&](U kind,U mode){
        assert(rd32(filter+4)==stream&&rd32(filter+8)==kind&&rd32(filter+76)==mode);
        assert(active==kind&&!rd32(0x10216fe8)&&!rd32(filter+72));
        U before=finished;
        close_filter_test({filter});
        assert(!active&&finished==before+1&&rd32(0x10216fe8)==filter&&!rd32(filter));
        assert(rd32(pool+20)==buffer&&!rd32(buffer)&&rd32(stream)==0x1234);
        assert(!rd32(pool+12)&&!rd32(pool+16)&&!rd32(0x10216fd4)&&!rd32(0x10216fd8));
        assert(rd32(filter-4)==128&&rd32(filter+128)==0xfacefeed);
    };
    for(U mode:{0u,1u}){
        for(U requested:{0xfffffffeu,0u,5u,9u,10u}){
            level=int(requested)<0?0xffffffffu:requested>9?9:requested;
            assert(deflator_test({mode,stream,requested})==filter);
            assert(!rd32(pool+20)&&rd32(filter+28)==buffer+4&&rd32(filter+32)==(mode?65535:65536));
            close_one(8,mode);
        }
        for(U limit:{0u,1u,65536u,0xffffffffu}){
            assert(inflator_test({mode,stream,limit})==filter);
            assert(rd32(filter+84)==(limit?limit:0xffffffffu));
            close_one(16,mode);
        }
    }
    for(auto test:{deflator_test,inflator_test,close_filter_test})test.report();
    free(g_mem);
}
