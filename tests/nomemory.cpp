// Run the generated CRT and inspect the guest throw at the dispatcher boundary.
#define GUEST_SIZE 65536u
#include <cassert>
#include <map>
#include <stdexcept>
#include "nomemory.inc"

alignas(16) static uint8_t arena[GUEST_SIZE];
uint8_t *g_mem=arena;
uint32_t g_watch_len,g_watch_base,g_dirty_count;
RecompDirty g_dirty[RECOMP_DIRTY_SLOTS];
void recomp_watch_hit(uint32_t,uint32_t,uint64_t){assert(false);}
using U=uint32_t;
static U top=4096;
static uint64_t generation=1;
uint64_t mem_generation(){return generation;}
U heap_alloc(U size,bool zero,U align){
    top=(top+align-1)&~(align-1);
    assert(gm_valid(top,size));
    if(zero)std::memset(g_mem+top,0,size);
    top+=size;
    return top-size;
}
bool heap_free(U){assert(false);return false;}
void crt::fail(const char *msg,U,uint64_t){throw std::runtime_error(msg);}
void crt::range(U p,uint64_t size){assert(size<=GUEST_SIZE && gm_valid(p,U(size)));}
U crt::string_length(U p,U unit,U){assert(unit==1);return std::strlen((char*)g_mem+p);}
static std::map<std::string,ImportShim> entries;
static std::map<U,void(*)(X86*)> methods;
void imports_register(const ImportShim *table,size_t n){
    for(size_t i=0;i<n;++i){
        auto &e=table[i];
        if(std::string(e.dll)=="msvcp71.dll")assert(entries.emplace(e.name,e).second);
    }
}
U imports_alloc_data(const char*,const char*){return 2048;}
U imports_resolve(const char*,const char *api){return api[0]=='?'&&api[1]=='w'?2012:2008;}
U imports_alloc_trampoline(const char*,const char*,void(*fn)(X86*),uint8_t){
    U address=3000+4*methods.size();
    methods.emplace(address,fn);
    return address;
}
struct Thrown{U object,info;};
void recomp_msvc_throw(X86*,U object,U info){throw Thrown{object,info};}

int main(){
    crt::register_cpp();
    assert(entries.size()==1);
    auto shim=entries.at("?_Nomemory@std@@YAXXZ");
    assert(shim.argc_stdcall==ARGC_CDECL);
    X86 cpu{};
    cpu.r[R_ESP]=256;
    wr32(256,123);
    auto invoke=[&]()->Thrown{
        try{shim.fn(&cpu);}catch(Thrown t){
            assert(cpu.r[R_ESP]==256 && rd32(256)==123);
            return t;
        }
        std::abort();
    };
    const auto first=invoke(),nested=invoke();
    assert(first.info==nested.info && first.object!=nested.object);
    auto table=rd32(first.info+12);
    assert(rd32(table)==2);
    for(U i=0;i<2;++i){
        auto type=rd32(table+4+4*i);
        assert(rd32(type+20)==12);
        assert(!std::strcmp((char*)g_mem+rd32(type+4)+8,i?".?AVexception@std@@":".?AVbad_alloc@std@@"));
        cpu.r[R_ECX]=512;
        wr32(260,first.object);
        methods.at(rd32(type+24))(&cpu);
        assert(rd32(512)==rd32(first.object) && rd32(520)==1);
        assert(rd32(516)!=rd32(first.object+4));
        assert(!std::strcmp((char*)g_mem+rd32(516),"bad allocation"));
    }
    cpu.r[R_ECX]=first.object;
    methods.at(rd32(first.info+4))(&cpu);
    assert(invoke().object==first.object);
    assert(!std::strcmp((char*)g_mem+rd32(nested.object+4),"bad allocation"));
    // The stock CRT reserves 16 slots. Overflow must leave live objects intact.
    for(U i=2;i<16;++i)assert(invoke().object==first.object+40*i);
    try{invoke();std::abort();}
    catch(const std::runtime_error& e){
        assert(!std::strcmp(e.what(),"nested CRT exception limit exceeded"));
    }
    assert(!std::strcmp((char*)g_mem+rd32(nested.object+4),"bad allocation"));
    cpu.r[R_ECX]=nested.object;
    methods.at(rd32(nested.info+4))(&cpu);
    assert(invoke().object==nested.object);
    ++generation;
    auto rebuilt=invoke();
    assert(rebuilt.object!=first.object && rebuilt.info!=first.info);
}
