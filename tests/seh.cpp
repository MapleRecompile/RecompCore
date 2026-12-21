// Actual i386 SEH dispatcher and kernel entry, with simulated guest callbacks.
#define GUEST_SIZE 65536u
#include "guest.h"
#include "imports.h"
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <setjmp.h>
#include <vector>

alignas(16) static uint8_t arena[GUEST_SIZE];
uint8_t *g_mem=arena;
uint32_t g_watch_len,g_watch_base,g_dirty_count;
RecompDirty g_dirty[RECOMP_DIRTY_SLOTS];
void recomp_watch_hit(uint32_t,uint32_t,uint64_t){assert(false);}
static X86 cpu{};
constexpr unsigned inner=6144,outer=8192,teb=128,sp=5500,storage=16000;
static unsigned live,depth,hooks,passes;
static bool supplied;
static unsigned heap_alloc(unsigned n,bool clear){
    assert(clear && n==80+0x2cc && live<2);
    const auto p=storage+1024*live++;
    std::memset(g_mem+p,0,n);
    return p;
}
static void heap_free(unsigned p){assert(live && p==storage+1024*(live-1));--live;}
static unsigned recomp_profile_depth(){return 4;}
unsigned recomp_callback_depth(){return depth;}
void recomp_callback_truncate(unsigned n){assert(n==0);depth=n;hooks|=1;}
static void recomp_profile_truncate(unsigned n){assert(n==4);hooks|=2;}
static void mods_hooks_unwind_to_esp(unsigned p){assert(p==outer);hooks|=4;}
static void sched_atomic_unwind_to_esp(unsigned p){assert(p==outer);hooks|=8;}
static void recomp_msvc_unwind_to_esp(X86 *c,unsigned p){assert(c==&cpu && p==outer);hooks|=16;}
static void recomp_msvc_seh_enter(X86*){++depth;}
static void recomp_msvc_seh_leave(X86*){assert(depth);--depth;}
static unsigned sched_free_run_leave(){return 0;}
void recomp_call(X86*,unsigned);
#undef LOGV
#undef LOGW
#define LOGV(...) ((void)0)
#define LOGW(...) ((void)0)
#define log_level() 2
#include "seh.inc"
#include "guest_filters.hpp"
#include "guest_seh3.hpp"
static const ImportShim filters[]={
#include "filter-entries.inc"
};
static unsigned filtered,answer,seh_slot,sequence;
static constexpr unsigned table=2500;
static void prepare_scopes(){
    wr32(outer-8,sp);wr32(outer-4,77);wr32(outer+8,table);wr32(outer+12,2);
    wr32(table,UINT32_MAX);wr32(table+4,3500);wr32(table+8,3400);
    wr32(table+12,0);wr32(table+16,0);wr32(table+20,3510);
    wr32(table+24,1);wr32(table+28,0);wr32(table+32,3520);
    sequence=0;
}
static unsigned dispatch3(unsigned record,unsigned context){
    cpu.r[R_ESP]=sp-64;
    wr32(sp-60,record);wr32(sp-56,outer);wr32(sp-52,context);wr32(sp-48,0);
    filters[seh_slot].fn(&cpu);
    assert(cpu.r[R_ESP]==sp-64 && cpu.r[R_EBP]==1234);
    cpu.r[R_ESP]=sp;
    return cpu.r[R_EAX];
}
static bool replace_filter;
static jmp_buf escape;
static unsigned invoke_filter(unsigned slot,unsigned a,unsigned b=0){
    const auto esp=cpu.r[R_ESP];
    cpu.r[R_ESP]=sp-64*(depth+1);
    const auto frame=cpu.r[R_ESP];
    wr32(frame,0x401000);wr32(frame+4,a);wr32(frame+8,b);
    filters[slot].fn(&cpu);
    assert(cpu.r[R_ESP]==frame && rd32(frame)==0x401000);
    assert(rd32(frame+4)==a && rd32(frame+8)==b);
    cpu.r[R_ESP]=esp;
    return cpu.r[R_EAX];
}

void recomp_call(X86 *c,unsigned target){
    assert(c==&cpu && target==3400 && c->eip==target && !recomp_seh_pending_target());
    if(seh_slot){
        assert(sequence==123 && rd32(outer+12)==UINT32_MAX && rd32(teb)==outer);
        assert(c->r[R_ESP]==sp && c->r[R_EBP]==outer+16);
        c->r[R_EBP]=1234;c->r[R_EAX]=42;
    }
    assert(c->r[R_EAX]==42 && rd32(teb)==outer && live==1 && depth==1);
    assert(rd32(storage+16)==15 && rd32(storage+76)==114);
    wr32(teb,END_CHAIN);
    recomp_seh_frame_leave(c);
    ++passes;
}

uint32_t guest_call(X86 *c,uint32_t fn,const uint32_t *args,int n){
    if(!n){
        assert(c->r[R_EBP]==outer+16 && !args);
        if(fn==3500){
            const auto pair=rd32(outer-4);
            assert(pair==sp-72 && rd32(pair)==storage && rd32(pair+4)==storage+80);
            assert(rd32(outer+12)==2 && !sequence);
            sequence=1;
            return answer;
        }
        assert((fn==3520 && rd32(outer+12)==1) || (fn==3510 && rd32(outer+12)==0));
        sequence=sequence*10+(fn==3520?2:3);
        return 0;
    }
    if(n==1){
        assert(c==&cpu && (fn==4000 || fn==4004) && args[0]==2400 && depth==0);
        ++filtered;++depth;
        if(answer==42)longjmp(escape,1);
        assert(invoke_filter(1,2400)==1);
        if(replace_filter)assert(invoke_filter(0,4004)==fn);
        --depth;
        return answer;
    }
    assert(c==&cpu && n==4 && !args[3] && rd32(teb)==inner);
    const auto record=args[0],reg=args[1],context=args[2];
    assert(rd32(context)==0x10003 && rd32(context+0xc4)==(seh_slot && depth==2?sp-72:sp));
    if(rd32(record+4)&2){
        assert(live==2 && depth==2 && reg==inner && fn==3100);
        assert(record==(supplied?storage:storage+1024) && context==storage+1024+80);
        assert(rd32(record)==(supplied?0xe0000011u:0xc0000027u));
        assert(rd32(record+4)==(supplied?3u:2u) && rd32(record+12)==3200);
        ++passes;
        return 1;
    }
    assert(depth==1 && live==1 && record==storage && context==storage+80);
    assert(rd32(record)==0xe0000011u && rd32(record+4)==1 && rd32(record+16)==15);
    if(reg==inner){assert(fn==3100 && !passes);++passes;return 1;}
    assert(reg==outer && fn==3104 && passes==1);
    if(seh_slot)return dispatch3(record,context);
    wr32(sp+4,outer);wr32(sp+8,3300);wr32(sp+12,supplied?record:0);wr32(sp+16,42);
    k_RtlUnwind(c);
    assert(recomp_seh_pending_target()==outer && rd32(teb)==outer && live==1);
    recomp_seh_intercept(c,3400);
    std::abort();
}

static void exercise(){
    hooks=passes=0;
    cpu.fs_base=teb;cpu.r[R_ESP]=sp;cpu.r[R_EBX]=123;
    wr32(teb,outer);wr32(teb+4,12000);wr32(teb+8,4096);
    wr32(outer,END_CHAIN);wr32(outer+4,3104);
    wr32(inner,outer);wr32(inner+4,3100);
    wr32(sp,3200);
    for(unsigned i=0;i<16;i++)wr32(2048+i*4,100+i);
    if(!setjmp(*recomp_seh_frame_enter(&cpu))){
        wr32(teb,inner);
        recomp_seh_raise(&cpu,0xe0000011,1,16,2048);
        std::abort();
    }
    recomp_seh_land(&cpu);
    assert(hooks==31 && passes==3 && !depth && !live && rd32(teb)==END_CHAIN);
    assert(cpu.r[R_ESP]==sp && cpu.r[R_EBX]==123 && cpu.r[R_EAX]==42);
    assert(state.dispatches.empty() && state.frames.empty() && !state.landing);
}
static void exercise_filters(){
    assert(filters[0].argc_stdcall==1 && filters[1].argc_stdcall==1 && filters[2].argc_stdcall==ARGC_CDECL);
    guest_filters::reset();
    cpu.r[R_ESP]=sp;
    assert(invoke_filter(1,2400)==1);
    assert(invoke_filter(0,4000)==0);
    assert(invoke_filter(2,0xc0000005,2400)==0 && !filtered);
    replace_filter=true;answer=UINT32_MAX;
    assert(invoke_filter(2,0xe06d7363,2400)==UINT32_MAX && filtered==1);
    replace_filter=false;
    assert(invoke_filter(0,4000)==4004);
    for(auto value:{0u,1u,17u}){
        answer=value;
        assert(invoke_filter(1,2400)==1);
    }
    assert(filtered==4);
    answer=42;
    if(!setjmp(escape)){invoke_filter(1,2400);std::abort();}
    depth=0;cpu.r[R_ESP]=sp;
    answer=UINT32_MAX;
    assert(invoke_filter(1,2400)==UINT32_MAX && filtered==6);
    assert(invoke_filter(0,0)==4000);
    assert(invoke_filter(1,2400)==1 && filtered==6);
    assert(invoke_filter(0,4004)==0);
    guest_filters::reset();
    assert(invoke_filter(0,0)==0);
}
static void exercise_seh3(unsigned slot){
    seh_slot=slot;
    assert(filters[slot].argc_stdcall==ARGC_CDECL && !strcmp(filters[slot].name,"_except_handler3"));
    assert(!strcmp(filters[slot].dll,slot==3?"msvcr71.dll":"msvcrt.dll"));
    cpu.r[R_EBP]=1234;
    prepare_scopes();
    using namespace guest_filters::seh3_detail;
    assert(valid(table,2) && !valid(table,4096) && !valid(UINT32_MAX,1));
    wr32(table+12,1);assert(!valid(table,2));wr32(table+12,0);
    wr32(storage+4,0);
    for(unsigned mode:{0u,UINT32_MAX}){
        answer=mode;sequence=0;
        assert(dispatch3(storage,storage+80)==(mode?0:1));
        assert(sequence==1 && rd32(outer-4)==77 && rd32(outer+12)==2);
    }
    for(unsigned flags:{2u,4u}){
        prepare_scopes();
        wr32(storage+4,flags);
        assert(dispatch3(storage,storage+80)==1 && sequence==23);
        assert(dispatch3(storage,storage+80)==1 && sequence==23);
    }
    prepare_scopes();
    answer=1;
    exercise();
    seh_slot=0;
}
int main(){
    exercise_filters();
    exercise();supplied=true;exercise();
    exercise_seh3(3);exercise_seh3(4);
}
