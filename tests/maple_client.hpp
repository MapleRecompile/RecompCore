#pragma once
#include "startup.hpp"
#include "imports.h"
#include "msvc_eh.h"
#include <cassert>
#include <cstdlib>
#include <cstring>
#include <map>
using U=uint32_t;
uint8_t *g_mem;
U g_watch_len,g_watch_base,g_dirty_count;
RecompDirty g_dirty[RECOMP_DIRTY_SLOTS];
void recomp_watch_hit(U,U,uint64_t){assert(false);}
const int recomp_resumable_stacks=1;
void recomp_callback_return(X86*){assert(false);}
void recomp_msvc_frame_leave(X86*){}
struct Block {U pc;void (*fn)(X86*);};
#include "guest.inc"

constexpr U sp=0x20000,ret=0x30000,teb=0x40000;
static U steps;
static void check_guest_state();
void s3_instruction(X86*,U pc,U n,uint64_t low,uint64_t high){
    assert(++steps<1000000&&n<=15&&pc>=image_base&&pc+n<=image_base+image_size);
    for(U i=0;i<n;i++)assert(rd8(pc+i)==uint8_t((i<8?low:high)>>(8*(i%8))));
}
void s3_verify_return(X86 *c,U pc){assert(c->eip==pc);}
void recomp_backedge_poll(){}
void recomp_div_error(X86*,U){std::abort();}
extern "C" int recomp_rep_bulk(X86*,U,int){return 0;}
void recomp_jump(X86 *c,U pc){recomp_call(c,pc);}
struct Entry {
    const char *name;
    U pc,count=0,total=0;
    U operator()(std::initializer_list<U> args){
        X86 cpu{};
        cpu.fs_base=teb;wr32(teb,UINT32_MAX);wr32(teb+24,teb);
        cpu.r[4]=sp;wr32(sp,ret);
        U top=sp+4,start=steps;
        for(U a:args){wr32(top,a);top+=4;}
        wr32(top,0xfacefeed);
        for(int i:{3,5,6,7})cpu.r[i]=0xabc0+i;
        recomp_call(&cpu,pc);
        assert(cpu.eip==ret&&cpu.r[4]==top&&rd32(top)==0xfacefeed);
        for(int i:{3,5,6,7})assert(cpu.r[i]==0xabc0u+i);
        assert(rd32(teb)==UINT32_MAX);
        check_guest_state();
        ++count;total+=steps-start;
        return cpu.r[0];
    }
    void report(){printf("%s %u %u\n",name,count,total);}
};
static void load_image(){
    g_mem=(uint8_t*)calloc(GUEST_SIZE,1);assert(g_mem);
    auto f=fopen("images.bin","rb");assert(f);
    assert(fread(g_mem+image_base,1,image_size,f)==image_size&&fgetc(f)==EOF);
    fclose(f);
}
