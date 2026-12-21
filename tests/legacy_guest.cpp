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
#include <algorithm>
#include <map>
#include <string>
#include <vector>
#include "memory.h"
struct Unsupported {};
struct Exit { U code; };
[[noreturn]] void s3_unsupported_arguments(X86*){throw Unsupported{};}
static U owned,target;
bool heap_free(U p){if(!owned||p!=owned)return false;owned=0;return true;}
U imports_resolve(const char *dll,const char *api){
    assert(std::string_view(dll)=="kernel32.dll"&&std::string_view(api)=="ExitProcess");
    return target;
}
static U called,last_size,reply;
U guest_call(X86 *c,U fn,const U *args,int n){
    if(fn==0x402000 || fn==0x402004){
        assert(n==1 && c->r[R_ESP]==64);
        called=fn;last_size=args[0];
        return reply;
    }
    assert(fn==0x401010&&n==1&&c->r[R_ESP]==64);
    throw Exit{args[0]};
}
#include "guest_crt.hpp"
static bool continue_startup;
#include "guest-policy.inc"
static std::map<std::string,ImportShim> table;
static std::set<std::string> seen;
void imports_register(const ImportShim *rows,size_t count){
    for(size_t i=0;i<count;i++){
        auto e=rows[i];
        auto key=std::string(e.dll)+"!"+e.name;
        assert(e.fn&&allowed(key)&&table.emplace(key,e).second);
    }
}
static void install(){
#include "guest-table.inc"
}
static X86 cpu;
static U call(std::string name,U a=0,U b=0,U self=0){
    auto e=table.at(name);
    assert(e.argc_stdcall==(self?0:ARGC_CDECL));
    seen.insert(name);
    cpu={};cpu.r[R_ESP]=64;cpu.r[R_ECX]=self;
    for(int i:{3,5,6,7})cpu.r[i]=0xabc0+i;
    wr32(64,0x401000);wr32(68,a);wr32(72,b);wr32(76,0xfeedface);
    auto check=[&]{
        assert(cpu.r[R_ESP]==64&&rd32(64)==0x401000&&rd32(68)==a&&rd32(72)==b&&rd32(76)==0xfeedface);
        for(int i:{3,5,6,7})assert(cpu.r[i]==0xabc0u+i);
    };
    try{e.fn(&cpu);}catch(...){check();throw;}
    check();return cpu.r[R_EAX];
}
template<class F> static void reject(F fn){
    try{fn();assert(false);}catch(const Unsupported&){}
}
int main(){
    auto allocation_routes=[](bool enabled){
        for(auto symbol:{"msvcp71.dll!?_Nomemory@std@@YAXXZ",
                         "msvcp80.dll!__recomp_crt_error_base_copy",
                         "msvcp80.dll!__recomp_crt_error_copy",
                         "msvcp80.dll!__recomp_crt_error_release",
                         "msvcr80.dll!??_Gexception@std@@UAEPAXI@Z",
                         "msvcr80.dll!?what@exception@std@@UBEPBDXZ"})
            assert(allowed(symbol)==enabled);
        assert(!allowed("msvcp80.dll!__recomp_crt_error_missing"));
        assert(!allowed("msvcp71.dll!__recomp_crt_error_release"));
    };
    allocation_routes(false);
    install();assert(table.empty());
    continue_startup=true;allocation_routes(true);install();assert(table.size()==11);
    const std::string setter="msvcr71.dll!?_set_new_handler@@YAP6AHI@ZP6AHI@Z@Z";
    const std::string invoke="msvcr71.dll!_callnewh";
    const std::string security="msvcr71.dll!__security_error_handler";
    assert(!allowed("msvcrt.dll!_callnewh")&&!allowed("msvcrt.dll!__security_error_handler"));
    assert(!call(invoke,99)&&!called);
    assert(!call(setter,0x402000));
    for(U value:{0u,1u,UINT32_MAX}){
        reply=value;called=0;
        assert(call(invoke,UINT32_MAX)==!!value && called==0x402000 && last_size==UINT32_MAX);
    }
    assert(call(setter,0x402004)==0x402000);
    assert(call(invoke,0)==1 && called==0x402004 && last_size==0);
    assert(call(setter,0)==0x402004);
    called=0;assert(!call(invoke,3)&&!called);
    call(setter,0x402000);
    table.clear();install();
    assert(!call(invoke,3)&&!called);
    reject([&]{call(security,1,0);});
    target=0x401010;
    try{call(security,1,UINT32_MAX);assert(false);}catch(const Exit& e){assert(e.code==3);}
    assert(!allowed("msvcr71.dll!div")&&!allowed("msvcr71.dll!_mbsstr"));
    for(int a:{INT32_MIN,-17,-1,0,1,17,INT32_MAX})for(int b:{INT32_MIN,-3,-1,0,1,3,INT32_MAX}){
        if(!b||(a==INT32_MIN&&b==-1)){reject([&]{call("msvcrt.dll!div",a,b);});continue;}
        int q=call("msvcrt.dll!div",a,b),r=cpu.r[R_EDX];
        assert(int64_t(q)*b+r==a&&q==a/b&&r==a%b);
    }
    auto find=[](const char *h,const char *n,U expected){
        strcpy((char*)g_mem+256,h);strcpy((char*)g_mem+512,n);
        assert(call("msvcrt.dll!_mbsstr",256,512)==expected);
        assert(!strcmp((char*)g_mem+256,h)&&!strcmp((char*)g_mem+512,n));
    };
    find("ababa","aba",256);find("aabc","abc",257);find("abc","A",0);
    find("","",256);find("a","ab",0);find("\xff\x80","\x80",257);
    wr8(GUEST_SIZE-1,'a');
    reject([]{call("msvcrt.dll!_mbsstr",GUEST_SIZE-1,512);});
    reject([]{call("msvcrt.dll!_mbsstr",256,0);});
    for(std::string prefix:{"msvcrt.dll!","msvcr71.dll!"}){
        auto dtor=prefix+"??1type_info@@UAE@XZ";
        wr32(1024,333);wr32(1028,owned=2048);wr32(1032,0x41412e);
        call(dtor,0,0,1024);call(dtor,0,0,1024);
        assert(!owned&&!rd32(1028)&&rd32(1024)==333&&rd32(1032)==0x41412e);
        wr32(1028,123);reject([&]{call(dtor,0,0,1024);});assert(rd32(1028)==123);
        reject([&]{call(dtor,0,0,GUEST_SIZE-8);});
        for(auto name:{"?terminate@@YAXXZ","_purecall"}){
            target=0;reject([&]{call(prefix+name);});
            target=0x401010;
            try{call(prefix+name);assert(false);}catch(const Exit& e){assert(e.code==3);}
        }
    }
    continue_startup=false;
    for(auto &[key,e]:table)assert(!allowed(key)&&seen.count(key));
}
