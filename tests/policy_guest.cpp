#define GUEST_SIZE 1048576u
#include "imports.h"
#include <cassert>
#include <string_view>
#include <set>

alignas(16) static uint8_t arena[GUEST_SIZE];
uint8_t *g_mem=arena;
uint32_t g_watch_len,g_watch_base,g_dirty_count;
RecompDirty g_dirty[RECOMP_DIRTY_SLOTS];
void recomp_watch_hit(uint32_t,uint32_t,uint64_t){assert(false);}
using U=uint32_t;
static U last;
void set_last_error(U code){last=code;}
#include <map>
#include "memory.h"
#include "guest_tokens.hpp"
#include "guest_policy.hpp"
#include "maple_imports.hpp"
#include "token-cases.inc"

static U cursor=8192;
static bool no_space=false;
static std::map<U,U> blocks;
U heap_alloc(U n,bool zero,U align){
    if(no_space)return 0;
    U p=(cursor+align-1)&~(align-1);
    assert(gm_valid(p,n));
    blocks[p]=n;cursor=p+n;
    std::memset(g_mem+p,zero?0:0xcc,n);
    return p;
}
U heap_size(U p){return blocks.count(p)?blocks.at(p):UINT32_MAX;}
bool heap_free(U p){return blocks.erase(p)!=0;}
static std::vector<std::string> names;
U guest_call(X86 *cpu,U fn,const U *args,int n){
    assert(fn==123&&n==1&&heap_size(*args)==9&&cpu->r[R_ESP]==64);
    names.emplace_back(reinterpret_cast<char*>(g_mem+*args));
    return arg(cpu,1)==1;
}
int main(){
    install(false);assert(table.empty());
    continue_startup=true;
    install(true);assert(table.size()==21);
    continue_startup=false;
    for(auto &[name,e]:table)assert(!allowed(std::string(e.dll)+"!"+name));
    continue_startup=true;
    constexpr U a=256,b=640,p=1024,q=1536,bad=GUEST_SIZE-1;
    wr8(a+5,5);
    auto allocate=[&](U count,U error){
        return call("AllocateAndInitializeSid",{a,count,32,544,0,0,0,0,0,0,p},error);
    };
    assert(!allocate(9,87));
    no_space=true;assert(!allocate(2,8));no_space=false;
    assert(allocate(2,0));
    U sid=rd32(p);
    assert(heap_size(sid)==16&&rd16(sid)==0x201&&rd8(sid+7)==5);
    assert(rd32(sid+8)==32&&rd32(sid+12)==544);
    assert(!call("InitializeSecurityDescriptor",{b,2},1305));
    assert(!call("InitializeSecurityDescriptor",{bad,1},87));
    wr32(b+20,42);
    assert(call("InitializeSecurityDescriptor",{b,1})&&rd32(b)==1&&rd32(b+20)==42);
    wr32(p+8,99);
    auto sacl=[&]{return call("GetSecurityDescriptorSacl",{b,p+4,p+8,p+12});};
    assert(sacl()&&!rd32(p+4)&&rd32(p+8)==99);
    assert(call("SetSecurityDescriptorSacl",{b,1,0,1}));
    assert(sacl()&&rd32(p+4)&&!rd32(p+8)&&rd32(p+12));
    assert(!call("SetSecurityDescriptorSacl",{b,1,bad,0},1336));
    assert(!call("GetSecurityDescriptorSacl",{b,p+4,p+8,bad},87));
    assert(!call("SetSecurityDescriptorDacl",{bad,1,0,0},1338));
    for(U i:{0u,32u}){
        wr32(q+i,i+3);wr32(q+i+4,i?3:1);wr32(q+i+28,sid);
    }
    auto entries=[&](U count){return call("SetEntriesInAclW",{count,q,0,p});};
    assert(!entries(2));
    U acl=rd32(p);
    assert(heap_size(acl)==56&&rd16(acl+2)==56&&rd16(acl+4)==2);
    assert(rd8(acl+8)==1&&rd16(acl+10)==24&&rd32(acl+12)==35);
    assert(!rd8(acl+32)&&rd32(acl+36)==3&&!memcmp(g_mem+acl+40,g_mem+sid,16));
    assert(call("SetSecurityDescriptorDacl",{b,1,acl,0})&&rd32(b+16)==acl);
    wr32(q+4,5);
    assert(entries(2)==87&&rd32(p)==acl);
    assert(!entries(1));
    U audit=rd32(p);
    assert(rd16(audit+8)==0x4002&&heap_size(audit)==32);
    assert(call("SetSecurityDescriptorSacl",{b,1,audit,0})&&rd16(b+2)==20);
    assert(sacl()&&rd32(p+4)&&rd32(p+8)==audit&&!rd32(p+12));
    wr16(audit+10,7);
    assert(!call("SetSecurityDescriptorSacl",{b,1,audit,1},1336));
    assert(call("SetSecurityDescriptorSacl",{b,0,bad,0})&&rd16(b+2)==4);
    assert(call("SetSecurityDescriptorDacl",{b,0,0,0})&&!rd16(b+2));
    wr32(q+28,bad);assert(entries(1)==1337);
    assert(!call("FreeSid",{sid}));
    assert(call("FreeSid",{sid},1337)==sid);
    assert(heap_free(acl)&&heap_free(audit));
    assert(call("LookupPrivilegeValueA",{0,text(a,"SeBackupPrivilege"),p}));
    assert(rd32(p)==17&&rd32(p+4)==0);
    assert(!call("LookupPrivilegeValueA",{0,text(a,"unknown"),p},1313)&&rd32(p)==17);
    assert(!call("LookupPrivilegeValueA",{0,a,bad},998));
    assert(!call("AdjustTokenPrivileges",{0,0,a,0,p,0},6)&&rd32(p)==17);
    {
        auto open=[&](U rights){assert(!guest_tokens.create(rights,b));return rd32(b);};
        U query=open(8),adjust=open(32),both=open(40);
        assert(query!=both&&adjust!=both);
        auto change=[&](U id,U all,U state,U size,U prev,U needed,U error=0){
            return call("AdjustTokenPrivileges",{id,all,state,size,prev,needed},error);
        };
        assert(!change(query,1,0,0,0,0,5));
        assert(!change(adjust,1,0,4,p,q,5)&&rd32(p)==17);
        assert(change(adjust,1,bad,0,0,bad));
        assert(!change(both,0,bad,0,0,0,998));
        wr32(a,0x40000000);
        assert(!change(both,0,a,0,0,0,998));
        wr32(a,1);wr32(a+4,rd32(p));wr32(a+8,0);wr32(a+12,2);
        assert(!change(both,0,a,3,p,q,122)&&rd32(q)==4&&rd32(p)==17);
        assert(!change(both,0,a,4,p,bad,998)&&rd32(p)==17);
        assert(!change(both,0,a,4,bad,q,998));
        wr32(p+4,99);
        assert(change(both,0,a,4,p,q,1300)&&rd32(q)==4&&!rd32(p)&&rd32(p+4)==99);
        wr32(a,0);
        assert(change(both,0,a,4,p,q));
        assert(guest_tokens.close(both)&&!guest_tokens.close(both));
        assert(!change(both,1,0,0,0,0,6));
        for(auto &[access,disable,count,prev,size,ok,error,out,needed]:token_cases){
            U id=open(access);
            wr32(a,count);wr32(a+4,17);wr32(a+8,0);wr32(a+12,2);
            wr32(p,77);wr32(p+4,88);wr32(p+8,99);
            assert(change(id,disable,a,size,prev?p:0,p+4,error)==ok);
            assert(rd32(p)==out&&rd32(p+4)==needed&&rd32(p+8)==99);
            assert(guest_tokens.close(id)&&!change(id,disable,a,size,prev?p:0,p+4,6));
        }
        guest_tokens.reset();
        assert(!change(adjust,1,0,0,0,0,6));
    }
    for(auto api:{"Process32First","Process32Next","Thread32First","Thread32Next"}){
        wr32(a,1);wr32(a+4,99);
        assert(!call(api,{UINT32_MAX,a},6));
        assert(!call(api,{42,a},24));
        wr32(a,api[0]=='P'?296:28);
        assert(!call(api,{42,a},6)&&rd32(a+4)==99);
    }
    auto launch=[&](U out,U error){return call("CreateProcessW",{p,0,0,0,0,0,0,0,b,out},error);};
    text(p,"test.exe",true);wr32(b,0);
    assert(!launch(q,87));wr32(b,68);
    assert(!launch(bad,998));
    memset(g_mem+q,0xcc,17);
    assert(!launch(q,5)&&!rd32(q)&&!rd32(q+12)&&rd8(q+16)==0xcc);
    assert(call("WinExec",{0,0},2)==2);
    assert(call("WinExec",{text(p,"test.exe"),0},5)==5);
    assert(!call("EnumSystemLocalesA",{0,1},87));
    assert(!call("EnumSystemLocalesA",{123,8},1004));
    assert(call("EnumSystemLocalesA",{123,1}));
    assert(names==std::vector<std::string>({"00000409","00000809"}));
    names.clear();assert(call("EnumSystemLocalesA",{123,2})&&names.size()==1);
    assert(blocks.empty());
    auto format=[&](U flags,U id,U cap,U error=0){return call("FormatMessageW",{flags,0,id,0x809,p,cap,0},error);};
    wr32(p,77);
    assert(!format(0x1000,5,1,122)&&rd32(p)==77);
    assert(!format(0x1000,999,64,317));
    assert(format(0x1000,5,20)==19&&rd16(p)=='A'&&rd16(p+36)=='\n'&&!rd16(p+38));
    assert(format(0x1300,5,24)==19&&heap_size(rd32(p))==48&&rd16(rd32(p))=='A');
    assert(heap_free(rd32(p))&&blocks.empty());
    constexpr U local=0x0100007f,other=0x010200c0;
    assert(!call("GetBestInterface",{local,p})&&rd32(p)==1);
    assert(call("GetBestInterface",{other,p})==1231&&rd32(p)==1);
    assert(call("GetBestInterface",{local,bad})==87);
    const U h=call("IcmpCreateFile",{}),second=call("IcmpCreateFile",{});
    assert(h&&h!=second&&second!=UINT32_MAX);
    auto ping=[&](U address,U buffer,U size,U error){
        return call("IcmpSendEcho",{h,address,buffer,4,0,q,size,100},error);
    };
    wr32(q,0xdeadbeef);
    assert(!ping(other,p,40,11002));
    assert(!ping(local,bad,40,87));
    assert(!ping(local,p,39,11001)&&rd32(q)==0xdeadbeef);
    wr32(q+32,0x33333333);
    assert(ping(local,q,40,0));
    assert(rd32(q)==local&&!rd32(q+4)&&!rd32(q+8)&&rd16(q+12)==4);
    assert(rd32(q+16)==q+28&&rd32(q+28)==0xdeadbeef&&rd32(q+32)==0x33333333);
    assert(call("IcmpCloseHandle",{h})&&!ping(local,p,40,6));
    assert(!call("IcmpCloseHandle",{h},6));
    assert(call("IcmpSendEcho",{second,local,0,0,0,q,36,100})&&!rd32(q+16));
    assert(call("IcmpCloseHandle",{second}));
    assert(seen.size()==table.size());
}
