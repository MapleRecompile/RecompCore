// Compile only reached functions from the consumer's generated source. All
// instruction bytes are checked against the relocated, hash-locked PE images.
#define GUEST_SIZE 0x11000000u
#include "startup.hpp"
#include "imports.h"
#include <cassert>
#include <cstdlib>
#include <cstring>
#include <set>

using U=uint32_t;
uint8_t *g_mem;
U g_watch_len,g_watch_base,g_dirty_count;
RecompDirty g_dirty[RECOMP_DIRTY_SLOTS];
void recomp_watch_hit(U,U,uint64_t){assert(false);}
const int recomp_resumable_stacks=1;
void recomp_callback_return(X86*){assert(false);}
static void range(U p,U n){assert(p&&gm_valid(p,n));}
[[noreturn]] static void fail(const char*,U,uint64_t){std::abort();}
static U fold(U,U){std::abort();}
struct Module {const char *dll;U base,size,unload,create,iat,module,helper,names[4];};
struct Block {U pc;void (*fn)(X86*);};
#include "guest.inc"

static const Module *current;
static U refs;
static U steps,comparisons,queries,selected,reply;
static constexpr U wcscmp_pc=0x10000,clock_pc=0x10010,info_pc=0x10020,qi_pc=0x10030;
static constexpr U output=0x11000,iid=0x11100,entry=0x11200,factory=0x11300,vt=0x11400;
static constexpr U name=0x11500,sp=0x20000,ret=0x30000,teb=0x40000;
void s3_instruction(X86*,U pc,U n,uint64_t low,uint64_t high){
    assert(++steps<20000&&n<=15&&pc>=current->base&&pc+n<=current->base+current->size);
    for(U i=0;i<n;i++)assert(rd8(pc+i)==uint8_t((i<8?low:high)>>(8*(i%8))));
}
void s3_verify_return(X86 *c,U pc){assert(c->eip==pc);}
void recomp_jump(X86 *c,U pc){assert(pc==0x10004fd6);recomp_call(c,pc);}
void recomp_call(X86 *c,U pc){
    for(auto block:blocks)if(pc==block.pc){
        if(pc==current->helper){
            assert(arg(c,0)==current->module&&arg(c,2)==iid);
            selected=arg(c,1);
            assert(selected>=current->base&&selected+16<=current->base+current->size);
        }
        return block.fn(c);
    }
    U pop=4;
    if(pc==wcscmp_pc){
        assert(arg(c,0)==name);
        ++comparisons;
        compare<2>(c);
    }else if(pc==clock_pc){
        set_eax(c,12345);
    }else if(pc==info_pc){
        assert(gm_valid(arg(c,0),36));
        std::memset(g_mem+arg(c,0),0,36);
        wr32(arg(c,0)+20,2);
        pop+=4;
    }else if(pc==qi_pc+4||pc==qi_pc+8){
        assert(arg(c,0)==factory&&refs);
        set_eax(c,pc==qi_pc+4?++refs:--refs);
        pop+=4;
    }else if(pc==qi_pc){
        assert(arg(c,0)==factory&&arg(c,1)==iid&&arg(c,2)==output);
        assert(rd32(output)==0);
        if(!reply)wr32(output,factory);
        set_eax(c,reply);
        ++queries;pop+=12;
    }else{
        fprintf(stderr,"%s: unknown call %x at %x\n",current->dll,pc,rd32(c->r[4]));
        std::abort();
    }
    c->eip=rd32(c->r[4]);c->r[4]+=pop;
}
static void invoke(U pc,U expected,U out=output){
    X86 cpu{};
    cpu.fs_base=teb;wr32(teb,0xffffffff);wr32(teb+24,teb);
    cpu.r[R_ESP]=sp;wr32(sp,ret);
    for(int i:{3,5,6,7})cpu.r[i]=0xabc0+i;
    U top=sp+4;
    if(pc==current->create){
        wr32(sp+4,name);wr32(sp+8,iid);wr32(sp+12,out);
        top+=12;
    }
    wr32(top,0xfacefeed);wr32(output,0xbadcafe);wr32(output+4,0xabc);
    recomp_call(&cpu,pc);
    if(cpu.r[R_EAX]!=expected)fprintf(stderr,"%s %x got %x expected %x\n",current->dll,pc,cpu.r[R_EAX],expected);
    assert(cpu.r[R_EAX]==expected&&cpu.eip==ret&&cpu.r[R_ESP]==top);
    assert(rd32(teb)==0xffffffff&&rd32(top)==0xfacefeed&&rd32(output+4)==0xabc);
    for(int i:{3,5,6,7})assert(cpu.r[i]==0xabc0u+i);
}
static void cdecl_call(U pc,std::initializer_list<U> args,U expected){
    X86 cpu{};
    cpu.fs_base=teb;wr32(teb,0xffffffff);wr32(teb+24,teb);
    cpu.r[R_ESP]=sp;wr32(sp,ret);
    for(int i:{3,5,6,7})cpu.r[i]=0xabc0+i;
    U end=sp+4;
    for(U arg:args){wr32(end,arg);end+=4;}
    wr32(end,0x12345678);
    recomp_call(&cpu,pc);
    assert(cpu.r[R_EAX]==expected&&cpu.eip==ret&&cpu.r[R_ESP]==sp+4);
    assert(rd32(teb)==0xffffffff&&rd32(end)==0x12345678);
    for(int i:{3,5,6,7})assert(cpu.r[i]==0xabc0u+i);
}
static void pcom(){
    constexpr U initialized=0x1001ca84,root=0x100063bc,ptr_error=0x80004003;
    wr32(0x10021138,info_pc);
    wr32(initialized,0);wr32(output,0xbadcafe);
    cdecl_call(0x10004cd1,{name,iid,output,0},0x800401f0);
    assert(rd32(output)==0xbadcafe);
    cdecl_call(0x100086ff,{output,0},0x80004005);
    wr32(initialized,1);
    cdecl_call(0x10004cd1,{name,iid,0,0},ptr_error);
    cdecl_call(0x100086ff,{0,output},ptr_error);
    cdecl_call(0x100086ff,{output,0},ptr_error);
    cdecl_call(0x10006411,{0,output,0},ptr_error);
    cdecl_call(0x10006411,{output,0,0},ptr_error);
    assert(rd32(output)==0xbadcafe);
    wr32(vt+4,qi_pc+4);wr32(vt+8,qi_pc+8);refs=1;
    cdecl_call(root,{0,0},ptr_error);
    cdecl_call(root,{output,0},0);assert(!rd32(output));
    wr32(output,factory);
    cdecl_call(root,{output,1},0);assert(refs==2);
    cdecl_call(root,{output,1},0);assert(refs==2);
    wr32(output,0);
    cdecl_call(root,{output,0},0);assert(rd32(output)==factory&&refs==3);
    wr32(output,0);
    cdecl_call(root,{output,1},0);assert(refs==2);
    cdecl_call(root,{output,0},0);assert(!rd32(output)&&refs==2);
    assert(!rd32(0x1001ca88)&&!rd32(0x1001ca8c));
    wr32(initialized,0);
}
int main(){
    g_mem=static_cast<uint8_t*>(calloc(GUEST_SIZE,1));assert(g_mem);
    FILE *f=fopen("images.bin","rb");assert(f);
    for(auto &m:modules)assert(fread(g_mem+m.base,1,m.size,f)==m.size);
    assert(fgetc(f)==EOF);fclose(f);
    // Synthetic delay slots used only by empty-cache cleanup and lock setup.
    wr32(0x10181cc4,clock_pc);wr32(0x10181cf8,info_pc);wr32(0x10049488,info_pc);
    wr32(factory,vt);wr32(vt,qi_pc);
    for(const auto &m:modules){
        current=&m;steps=comparisons=queries=0;
        wr32(m.iat,wcscmp_pc);
        for(U refs:{1,2,0}){
            wr32(m.module+20,refs);
            invoke(m.unload,refs?1:0);
            assert(rd32(m.module+20)==refs);
        }
        // Simulate an initialized ATL module with an empty object map.
        wr32(m.module,0x34);wr32(m.module+16,entry);
        std::memset(g_mem+entry,0,80);
        wr16(name,'?');wr16(name+2,0);
        selected=0;
        invoke(m.create,0x80040111);
        assert(!rd32(output)&&selected);
        const U unknown=selected;
        invoke(m.create,0x80004003,0);
        assert(rd32(output)==0xbadcafe);
        std::set<U> classes;
        for(U address:m.names){
            if(!address)break;
            U offset=0;
            do{
                assert(offset<126);
                wr16(name+offset,rd16(address+offset));offset+=2;
            }while(rd16(name+offset-2));
            assert(offset>2);
            wr32(entry,0);
            selected=0;
            invoke(m.create,0x80040111);
            assert(selected&&selected!=unknown&&!rd32(output));
            classes.insert(selected);
            // Install a cached synthetic class factory, retaining the real
            // DLL's name-to-CLSID comparison and QueryInterface forwarding.
            std::memcpy(g_mem+entry+96,g_mem+selected,16);
            wr32(entry,entry+96);wr32(entry+8,0x1234);wr32(entry+16,factory);
            const U before=queries;
            wr8(entry+111,rd8(entry+111)^1);
            invoke(m.create,0x80040111);
            assert(!rd32(output)&&queries==before);
            wr8(entry+111,rd8(entry+111)^1);
            for(U hr:{0u,0x80004002u}){
                reply=hr;
                invoke(m.create,hr);
                assert(rd32(output)==(hr?0:factory));
            }
            assert(queries==before+2);
        }
        assert(!classes.empty()&&comparisons&&queries);
        if(m.base==0x10000000)pcom();
        printf("%s %u %u %u %u\n",m.dll,unsigned(classes.size()),comparisons,queries,steps);
    }
    free(g_mem);
}
void recomp_backedge_poll(){}
