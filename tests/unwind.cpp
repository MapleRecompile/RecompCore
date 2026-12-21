// Synthetic VC8 stack with an inner cleanup and a live outer catch checkpoint.
// The guest callbacks and scheduler hooks below are observations, not an OS.
#define GUEST_SIZE 65536u
#include "guest.h"
#include "imports.h"
#include <cassert>
#include <cstring>
#include <cstdio>
#include <cstdlib>
#include <setjmp.h>
#include <vector>

alignas(16) static uint8_t arena[GUEST_SIZE];
uint8_t *g_mem=arena;
uint32_t g_watch_len,g_watch_base,g_dirty_count;
RecompDirty g_dirty[RECOMP_DIRTY_SLOTS];
void recomp_watch_hit(uint32_t,uint32_t,uint64_t){assert(false);}
static X86 cpu{};
constexpr uint32_t outer=8192,inner=6144,stack=8000,teb=128,object=2048;
static uint32_t hooks,depth;
static std::vector<uint32_t> actions;
static const char *frame_name="msvcr80.dll!__CxxFrameHandler3";
static uint32_t version=0x19930522;
const char *imports_describe(uint32_t pc){
    return pc==405||pc==505?frame_name:nullptr;
}
uint32_t recomp_callback_depth(){return depth;}
void recomp_callback_truncate(uint32_t d){assert(!d);hooks|=1;}
static uint32_t recomp_profile_depth(){return 7;}
static void recomp_profile_truncate(uint32_t d){assert(d==7);hooks|=2;}
static void mods_hooks_unwind_to_esp(uint32_t p){assert(p==stack);hooks|=4;}
static void sched_atomic_unwind_to_esp(uint32_t p){assert(p==stack);hooks|=8;}
static void recomp_seh_callback_leave(X86 *c,uint32_t d){assert(c==&cpu&&d==1);hooks|=16;}
static bool mixed,record_live;
constexpr uint32_t record=16000,foreign=7000;
[[noreturn]] static void invalid_chain(X86*,uint32_t,uint32_t,const char*){std::abort();}
static uint32_t heap_alloc(uint32_t size,bool clear){
    assert(mixed && !record_live && size==80+0x2cc && clear);
    std::memset(g_mem+record,0,size);
    record_live=true;
    return record;
}
static void heap_free(uint32_t ptr){
    assert(mixed && record_live && ptr==record);
    record_live=false;
}
static void recomp_msvc_unwind_to_esp(X86*,uint32_t);
[[noreturn]] static void fail(const char *why,uint32_t address=0){
    std::fprintf(stderr,"%s at %x\n",why,address);
    std::abort();
}
#include "unwind.inc"

static bool reference;
uint32_t guest_call(X86 *c,uint32_t fn,const uint32_t *args,int n){
    assert(c==&cpu);
    if(fn==3200 || fn==3204){
        assert(mixed && record_live && state.unwinding==1 && n==4);
        assert(args[0]==record && args[1]==(fn==3200?foreign:foreign+16));
        assert(rd32(teb)==args[1] && args[2]==record+80 && !args[3]);
        assert(rd32(record)==0xe06d7363 && rd32(record+4)==2 && rd32(record+12)==0x405000);
        assert(rd32(record+16)==3 && rd32(record+20)==0x19930520);
        assert(rd32(record+24)==object && rd32(record+28)==1300);
        assert(rd32(args[2])==0x10003 && rd32(args[2]+0xc4)==6000);
        assert(rd32(args[2]+0xb8)==0x405005 && rd32(args[2]+0xb4)==inner+12);
        actions.push_back(fn);
        return 1;
    }
    assert(!n);
    actions.push_back(fn);
    ++depth;
    if(fn==3100||fn==3104){
        assert(state.unwinding==1 && c->r[R_EBP]==inner+12);
        assert(rd32(inner+8)==(fn==3100?0:END));
    }else if(fn==3108){
        assert(state.unwinding==1 && c->r[R_EBP]==outer+12 && !rd32(outer+8));
    }else if(fn==3112){
        assert(!state.unwinding && c->r[R_EBP]==outer+12 && rd32(teb)==outer);
        assert(state.catches.size()==1 && state.catches.back()->callback_depth==depth);
        assert(rd32(outer+28)==(reference?object:rd32(object)));
    }else{
        assert(fn==3116 && state.unwinding==1 && c->r[R_ECX]==object);
    }
    --depth;
    return 4096;
}

static void exercise(){
    actions.clear();
    hooks=0;
    cpu.fs_base=teb;
    wr32(teb,outer);wr32(teb+4,12000);wr32(teb+8,4096);
    for(auto reg:{outer,inner}){
        bool top=reg==outer;
        uint32_t handler=top?400:500,info=top?600:700,map=top?800:900;
        wr32(reg,top?END:outer);wr32(reg+4,handler);wr32(reg+8,1);
        wr8(handler,0xb8);wr32(handler+1,info);
        wr32(info,version);wr32(info+4,2);wr32(info+8,map);
        wr32(map,END);wr32(map+4,top?0:3104);
        wr32(map+8,0);wr32(map+12,top?3108:3100);
    }
    if(mixed){
        wr32(inner,foreign);wr32(foreign,foreign+16);wr32(foreign+4,3200);
        wr32(foreign+16,outer);wr32(foreign+20,3204);
    }
    // One typed outer handler, with a four-byte by-value or reference catch.
    wr32(612,1);wr32(616,1000);wr32(1004,1);wr32(1012,1);wr32(1016,1100);
    wr32(1100,reference?8:0);wr32(1104,1200);wr32(1108,16);wr32(1112,3112);
    std::memcpy(gm_ptr(1208),".H",3);
    wr32(1304,3116);wr32(1312,1400);wr32(1400,1);wr32(1404,1500);
    wr32(1500,1);wr32(1504,1200);wr32(1512,END);wr32(1520,4);
    wr32(object,0x12345678);
    cpu.r[R_ESP]=stack;cpu.r[R_EBP]=outer+12;
    cpu.r[R_EBX]=11;cpu.r[R_ESI]=12;cpu.r[R_EDI]=13;
    auto *env=recomp_msvc_frame_enter(&cpu,400,600);
    if(!setjmp(*env)){
        wr32(teb,inner);
        cpu.r[R_EBP]=inner+12;cpu.r[R_ESP]=6000;
        cpu.r[R_EBX]=cpu.r[R_ESI]=cpu.r[R_EDI]=0;
        cpu.eip=0x405000;wr32(6000,0x405005);
        wr32(6004,object);wr32(6008,1300);
        if(version==0x19930522)throw_exception(&cpu);
        else {
            // The guest handler stub loads FuncInfo into EAX before its tail jump.
            const unsigned rec=18000;
            wr32(6004,rec);wr32(6008,inner);wr32(6012,19000);wr32(6016,0);
            cpu.r[R_EAX]=700;
            wr32(rec,0xc0000005);wr32(rec+4,0);
            frame_handler3(&cpu);
            assert(cpu.r[R_EAX]==1 && cpu.r[R_ESP]==6000 && actions.empty());
            wr32(rec,0xe06d7363);wr32(rec+16,3);wr32(rec+20,version);
            wr32(rec+24,object);wr32(rec+28,1300);
            cpu.r[R_EAX]=700;
            frame_handler3(&cpu);
        }
        std::abort();
    }
    assert(recomp_msvc_frame_land(&cpu)==4096 && cpu.eip==4096 && cpu.r[R_EAX]==4096);
    assert(cpu.r[R_EBP]==outer+12 && cpu.r[R_ESP]==stack && rd32(teb)==outer);
    assert(cpu.r[R_EBX]==11 && cpu.r[R_ESI]==12 && cpu.r[R_EDI]==13);
    assert(hooks==31 && !record_live);
    std::vector<uint32_t> expected{3100,3104,3108,3112,3116};
    if(mixed)expected.insert(expected.begin()+2,{3200,3204});
    assert(actions==expected);
    wr32(teb,END);
    recomp_msvc_frame_leave(&cpu);
    assert(state.frames.empty() && state.catches.empty() && !state.unwinding && !state.landing);
}
int main(){
    for(bool with_seh:{false,true}){
        mixed=with_seh;
        reference=false;exercise();
        reference=true;exercise();
    }
#ifdef CORE_LEGACY_FRAME_TEST
    for(auto invalid:{"other.dll!__CxxFrameHandler","msvcr71.dll!__cxxframehandler","msvcrt!__CxxFrameHandler"}){
        frame_name=invalid;
        assert(!frame_handler(405));
    }
    for(auto alias:{"MSVCRT.dll!__CxxFrameHandler","mSvCr71.DLL!__CxxFrameHandler"}){
        frame_name=alias;
        version=alias[0]=='M'?0x19930520:0x19930521;
        for(bool with_seh:{false,true}){
            mixed=with_seh;
            reference=false;exercise();
            reference=true;exercise();
        }
    }
#endif
    std::puts("VC8 and mixed SEH: value, reference, cleanup order and landing OK");
}
