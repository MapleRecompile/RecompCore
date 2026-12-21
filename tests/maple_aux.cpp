// Compile only reached functions from the consumer's generated source. All
// instruction bytes are checked against the relocated, hash-locked PE images.
#define GUEST_SIZE 0x10800000u
#include "startup.hpp"
#include "imports.h"
#include <cassert>
#include <cstdlib>
#include <cstring>
#include <initializer_list>
#include <set>

using U=uint32_t;
uint8_t *g_mem;
U g_watch_len,g_watch_base,g_dirty_count;
RecompDirty g_dirty[RECOMP_DIRTY_SLOTS];
void recomp_watch_hit(U,U,uint64_t){assert(false);}
const int recomp_resumable_stacks=1;
void recomp_callback_return(X86*){assert(false);}
struct Block {U pc;void (*fn)(X86*);};
#include "guest.inc"

constexpr U sp=0x20000,ret=0x30000,teb=0x40000,lock=0x50000,url=0x51000,props=0x60000;
constexpr U manager=0x1057ea88,vectorBase=manager+0x20dc8,items=0x71000;
static U guard,phase,inner,freed,target;
static bool releasing;
static U steps,releases,callbacks,reply,budget,allocated;
static std::set<U> live;
void s3_instruction(X86*,U pc,U n,uint64_t low,uint64_t high){
    assert(++steps<100000&&n<=15);
    assert((pc>=0x10400000&&pc+n<=0x10400000+size_nmconew)||(pc>=0xfa0000&&pc+n<=0xfa0000+size_nmcogame)||(pc>=0xea0000&&pc+n<=0xea0000+size_ijl15));
    for(U i=0;i<n;i++)assert(rd8(pc+i)==uint8_t((i<8?low:high)>>(8*(i%8))));
}
void s3_verify_return(X86 *c,U pc){assert(c->eip==pc);}
void recomp_backedge_poll(){}
void recomp_div_error(X86*,U){std::abort();}
extern "C" int recomp_rep_bulk(X86*,U,int){return 0;}
void recomp_jump(X86*,U pc){fprintf(stderr,"jump %x\n",pc);std::abort();}
void recomp_call(X86 *c,U pc){
    for(auto block:blocks)if(pc==block.pc)return block.fn(c);
    auto a=[&](U i){return arg(c,i);};
    U result=0,n=0;
    switch(pc){
    case 0x104d1160:
        if(releasing&&phase==1){
            assert(a(0)==manager+0x20db8);
            inner=c->r[R_ECX];assert(inner==c->r[R_EBP]-16);
            phase=2;n=1;break;
        }
        assert(!phase&&a(0)==0x105c5eac&&rd32(lock+12)==42);
        if(releasing)assert(rd32(c->r[R_EBP]+8)==target);
        else for(U i=0;i<4;++i)assert(rd32(c->r[R_EBP]+8+4*i)==11*(i+1));
        guard=c->r[R_ECX];assert(guard==c->r[R_EBP]-4);
        phase=1;n=1;break;
    case 0x10490c10:
        assert(phase==1&&a(0)==11);
        phase=2;break;
    case 0x10517860:
        assert(phase==2&&a(0)>=items&&a(1)==a(0)+4&&a(1)+a(2)==rd32(vectorBase+4));
        assert(a(1)+a(2)<=items+20);
        memmove(g_mem+a(0),g_mem+a(1),a(2));result=a(0);break;
    case 0x1054217c:assert(phase==2&&target);result=0x8765;break;
    case 0x10542178:
        assert(phase==2&&a(0)==0x8765&&!a(1)&&a(2)==target);
        for(U p=items;p<rd32(vectorBase+4);p+=4)assert(rd32(p)!=target);
        ++freed;n=3;result=1;break;
    case 0x104d1190:
        if(releasing&&inner){
            assert(phase==2&&c->r[R_ECX]==inner);
            inner=0;break;
        }
        assert(phase==2&&c->r[R_ECX]==guard);
        phase=3;result=0xdead;break;
    case 0xfa42a0:assert(a(0)==0xfd82f8||(a(0)==0xfd8348&&a(2)==1));break;
    case 0xfd80c8:result=42;break;
    case 0xfd80cc:
        assert(a(0)==lock+8&&a(1)==1&&!a(2)&&!rd32(lock+8));
        wr32(lock+8,1);n=3;break;
    case 0xfd8098:
        assert(a(0)==lock+8&&rd32(lock+8)==1&&!rd32(lock+12)&&!rd32(lock+16));
        wr32(lock+8,0);++releases;n=1;break;
    case 0xfd8038:assert(a(0)==url);result=strlen((char*)g_mem+url);n=1;break;
    case 0xfd8034:
        assert(!a(0)&&!a(1)&&a(2)==url&&a(3)==strlen((char*)g_mem+url)+1);
        assert(a(4)>sp-300&&a(4)+2*a(5)<=sp&&a(5)==a(3));
        for(U i=0;i<a(3);++i)wr16(a(4)+2*i,rd8(url+i));
        result=a(3);n=6;break;
    case 0x70000:case 0x70004:
        assert(rd32(lock+12)==42&&rd32(lock+16)==1);
        if(pc==0x70000)assert(a(0)==11&&a(1)==22&&a(2)==33&&a(3)==44);
        else assert(a(0)==url);
        ++callbacks;result=reply;break;
    case 0xee7210:
        assert(a(0)&&a(0)<0x100000&&a(1)==1);
        if(budget){
            --budget;result=0x100000+allocated;allocated+=(a(0)+15)&~15u;
            assert(allocated<0x800000&&live.insert(result).second);
        }
        break;
    case 0xee728a:assert(!a(0)||live.erase(a(0))==1);break;
    case 0xec7c90:case 0xec7d50:assert(live.count(a(0)));break;
    case 0xec7930:break;
    case 0xec7ab0:assert(live.count(a(0)));break;
    case 0xec7c80:
        assert(gm_valid(a(0),a(1))&&a(1)<=0x8000);
        memset(g_mem+a(0),0,a(1));break;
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
    U before=releases;
    recomp_call(&cpu,pc);
    if(pc>=0xfa0000){
        assert(releases==before+1&&!rd32(lock+8)&&!rd32(lock+12)&&!rd32(lock+16));
        assert(cpu.r[R_ESP]==sp+4);
        cpu.r[R_ESP]+=4*args.size();
    }
    assert(cpu.eip==ret&&cpu.r[R_ESP]==top&&rd32(top)==0xfacefeed);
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
    assert(fread(g_mem+0xfa0000,1,size_nmcogame,f)==size_nmcogame);
    assert(fread(g_mem+0xea0000,1,size_ijl15,f)==size_ijl15);
    assert(fread(g_mem+0x10400000,1,size_nmconew,f)==size_nmconew&&fgetc(f)==EOF);
    fclose(f);
    TEST(NMCO_CallNMFunc);TEST(NMCO_MemoryFree);TEST(NMCO_SetLocale);TEST(NMCO_SetLocaleAndRegion);
    TEST(NMCO_SetPatchOption);TEST(NMCO_SetUseFriendModuleOption);TEST(NMCO_SetUseNGMOption);
    TEST(NMCO_SetVersionFileUrlA);TEST(ijlInit);TEST(ijlFree);TEST(ijlRead);TEST(ijlWrite);
    for(U i:{0xfd80c8,0xfd80cc,0xfd8098,0xfd8038,0xfd8034})wr32(i,i);
    wr32(0xfe617c,lock);wr8(0xfe6168,1);
    for(U v:{1u,0u,7u}){
        assert(NMCO_SetPatchOption_test({v})==1&&rd32(0xfe50d4)==v);
        assert(NMCO_SetUseFriendModuleOption_test({v})==1&&rd32(0xfe50d8)==v);
        assert(NMCO_SetUseNGMOption_test({v})==1&&rd32(0xfe6170)==v);
    }
    NMCO_MemoryFree_test({url});assert(!callbacks);
    wr32(0xfe6198,0x70004);NMCO_MemoryFree_test({url});assert(callbacks==1);
    wr32(0xfe618c,0x70000);
    for(U v:{0u,1u,0x1234u}){
        reply=v;assert(NMCO_CallNMFunc_test({11,22,33,44})==v);
    }
    assert(callbacks==4);
    wr32(0xfe618c,NewDispatch);
    Case dispatch{"NewDispatch",NMCO_CallNMFunc};
    assert(dispatch({11,22,33,44})==0&&phase==3);
    // Start with a constructed manager and five tracked pointers.
    wr32(0xfe6198,NewRelease);
    wr32(0x105a2478,1);
    for(U i:{0x1054217cu,0x10542178u})wr32(i,i);
    wr32(vectorBase,items);wr32(vectorBase+4,items+20);wr32(vectorBase+8,items+20);
    for(U i=0;i<5;++i)wr32(items+4*i,url+16*i);
    Case release{"NewRelease",NMCO_MemoryFree};
    auto drop=[&](U p,U count){
        phase=0;target=p;
        release({p});
        assert(phase==3&&!inner&&freed==count&&rd32(vectorBase)==items);
        assert(rd32(vectorBase+4)==items+20-count*4&&rd32(vectorBase+8)==items+20);
    };
    releasing=true;
    drop(0,0);
    drop(url+80,0);
    drop(url+16,1);
    assert(rd32(items)==url&&rd32(items+4)==url+32&&rd32(items+8)==url+48);
    drop(url+16,1);
    drop(url+64,2);
    drop(url,3);
    drop(url+32,4);
    drop(url+48,5);
    drop(url+48,5);
    releasing=false;
    for(U v:{0u,1033u}){
        assert(!NMCO_SetLocale_test({v}));
        assert(!NMCO_SetLocaleAndRegion_test({v,1}));
    }
    strcpy((char*)g_mem+url,"local/version.txt");
    assert(NMCO_SetVersionFileUrlA_test({url})==1);
    memset(g_mem+url,'a',127);wr8(url+127,0);
    assert(NMCO_SetVersionFileUrlA_test({url})==1);
    // One locale and one region in synthetic search trees.
    wr32(0xfe6154,0x52000);wr32(0x52010,1033);wr32(0x52014,0x53000);
    wr32(0x5301c,0x54000);wr32(0x54010,1);wr32(0x54014,0x55000);
    assert(NMCO_SetLocale_test({1033})==1);
    assert(rd32(0xfe6148)==1033&&rd32(0xfe50d0)==1033&&rd32(0xfe50dc)==3);
    assert(!rd32(0xfe618c)&&!rd32(0xfe6198));
    assert(NMCO_SetLocaleAndRegion_test({1033,1})==1);
    assert(rd32(0xfe614c)==1&&rd32(0xfe616c)==1);
    wr32(props-4,0xabc);wr32(props+0x5000,0xdef);
    assert(ijlInit_test({props})==U(-5)&&live.empty());
    budget=1;assert(ijlInit_test({props})==U(-5));
    // IJL retains the dispatch table on second-allocation failure.
    assert(live.size()==1&&live.count(rd32(props+0x3848)));
    assert(!ijlFree_test({props})&&live.empty());
    budget=8;assert(!ijlInit_test({props}));
    assert(rd32(props+20)==3&&rd32(props+80)==75&&!live.empty());
    for(U mode:{0xffffffffu,0x1000u}){
        U r=ijlRead_test({props,mode}),w=ijlWrite_test({props,mode});
        assert(r==U(-8)&&w==U(-8)&&rd32(props+0x58)==mode);
    }
    assert(!ijlFree_test({props})&&live.empty());
    assert(rd32(props-4)==0xabc&&rd32(props+0x5000)==0xdef);
    for(auto test:{NMCO_CallNMFunc_test,NMCO_MemoryFree_test,NMCO_SetLocale_test,NMCO_SetLocaleAndRegion_test,
                   NMCO_SetPatchOption_test,NMCO_SetUseFriendModuleOption_test,NMCO_SetUseNGMOption_test,
                   NMCO_SetVersionFileUrlA_test,ijlInit_test,ijlFree_test,ijlRead_test,ijlWrite_test})test.report();
    dispatch.report();release.report();
    free(g_mem);
}
