// Exercise the generated arena and Win32 entry points in a bounded guest.
#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <map>
#include <string>
#include <vector>
constexpr uint32_t HEAP_BASE=4096, HEAP_LIMIT=131072, ERROR_INVALID_HANDLE_=6;
static uint8_t g_mem[HEAP_LIMIT];
struct X86 { uint32_t args[4], eax; };
unsigned arg(X86 *c,unsigned i){return c->args[i];}
void set_eax(X86 *c,unsigned value){c->eax=value;}
uint32_t last_error;
void set_last_error(uint32_t value){last_error=value;}
enum Kind { H_HEAP,H_EVENT };
std::map<unsigned,Kind> objects;
auto &handles(){return objects;}
unsigned serial=0;
unsigned handle_new(Kind kind){objects[++serial]=kind;return serial;}
bool handle_get(unsigned h,Kind kind){return objects.count(h) && objects.at(h)==kind;}
unsigned g_process_heap=handle_new(H_HEAP);
#define LOGW(...)
#define recomp_env(key) nullptr
#define win32_return_chain(...) std::vector<uint32_t>{}
#define win32_stack_return_candidates(...) std::vector<uint32_t>{}
static const X86* guest_current_context(){return nullptr;}
uint32_t heap_alloc(uint32_t,bool=false,uint32_t=16);
#include "arena.inc"
unsigned call(void (*fn)(X86*),unsigned h=0,unsigned flags=0,unsigned p=0,unsigned n=0){
    X86 cpu{{h,flags,p,n},0xfeed};
    last_error=123;
    fn(&cpu);
    return cpu.eax;
}
int main(){
    heap_reset();
    std::memset(g_mem+HEAP_BASE,0xab,HEAP_ARENA_BYTES);
    auto proc=call(k_GetProcessHeap), a=call(k_HeapCreate), b=call(k_HeapCreate);
    auto p=call(k_HeapAlloc,a,8,23), q=call(k_HeapAlloc,b,0,18);
    assert(p==HEAP_BASE && q==p+32 && call(k_HeapSize,a,0,p)==23);
    for (unsigned i=0;i<23;i++) assert(!g_mem[p+i]);
    g_mem[p]=42;
#ifdef OWNED
    // q blocks expansion. A moving resize would otherwise succeed.
    assert(!call(k_HeapReAlloc,a,0x18,p,700) && last_error==123);
    assert(heap_size(p)==23 && g_mem[p]==42 && heap_size(q)==18 && g_mem[q]==0xab);
    assert(call(k_HeapReAlloc,a,0x18,p,32)==p);
    for (unsigned i=23;i<32;i++) assert(!g_mem[p+i]);
    assert(call(k_HeapReAlloc,a,0x10,p,23)==p);
#endif
    auto moved=call(k_HeapReAlloc,a,8,p,700);
    assert(moved!=p && moved && g_mem[moved]==42 && !heap_owns(p));
    for (unsigned i=23;i<700;i++) assert(!g_mem[moved+i]);
    assert(!call(k_HeapReAlloc,a,0,moved,UINT32_MAX) && heap_size(moved)==700);
    assert(call(k_HeapReAlloc,a,0,moved,17)==moved);
    assert(call(k_HeapReAlloc,a,8,moved,520)==moved && heap_size(moved)==520);
    std::printf("%u %u %u %u %u\n",p,q,moved,heap_size(moved),g_mem[moved]);
#ifdef OWNED
    for (auto other:{b,proc,handle_new(H_EVENT),999u}) {
        assert(!call(k_HeapFree,other,0,moved));
        assert(!call(k_HeapReAlloc,other,0,moved,1024));
        assert(call(k_HeapSize,other,0,moved)==UINT32_MAX);
        assert(last_error==123 && heap_size(moved)==520 && g_mem[moved]==42);
    }
    auto recycled=heap_alloc(17);
    assert(recycled==p && call(k_HeapSize,proc,0,recycled)==17);
    auto r=call(k_HeapAlloc,a,0,72), s=call(k_HeapAlloc,a,0,400);
    auto z=call(k_HeapAlloc,a,0,0);
    assert(z && call(k_HeapSize,a,0,z)==0);
    assert(call(k_HeapFree,a,0,r) && !call(k_HeapFree,a,0,r));
    assert(call(k_HeapDestroy,a) && !heap_owns(moved) && !heap_owns(s) && !heap_owns(z));
    assert(!call(k_HeapAlloc,a,0,1) && !call(k_HeapDestroy,a) && last_error==6);
    assert(!call(k_HeapDestroy,proc) && call(k_HeapSize,proc,0,recycled)==17);
    assert(call(k_HeapFree,proc,0,recycled) && call(k_HeapSize,b,0,q)==18);
    assert(call(k_HeapDestroy,b) && !heap_owns(q));
    // Process and private heaps both permit growth into a free neighbour.
    auto own=call(k_HeapCreate);
    for (auto h:{proc,own}) {
        auto block=call(k_HeapAlloc,h,0,16), guard=call(k_HeapAlloc,h,0,16);
        g_mem[block]=71;
        assert(!call(k_HeapReAlloc,h,0x10,block,64));
        assert(call(k_HeapFree,h,0,guard));
        std::memset(g_mem+block+16,0xab,48);
        assert(call(k_HeapReAlloc,h,0x18,block,64)==block);
        assert(call(k_HeapSize,h,0,block)==64 && g_mem[block]==71);
        for (unsigned i=16;i<64;i++) assert(!g_mem[block+i]);
        assert(call(k_HeapReAlloc,h,0x10,block,1)==block);
        assert(call(k_HeapFree,h,0,block));
    }
    assert(call(k_HeapDestroy,own));
    for (unsigned i=1;i<=16;++i) {
        auto h=call(k_HeapCreate);
        auto fresh=call(k_HeapAlloc,h,0,i);
        assert(fresh==HEAP_BASE && call(k_HeapSize,h,0,fresh)==i);
        assert(!call(k_HeapFree,proc,0,fresh) && !call(k_HeapFree,a,0,fresh));
        assert(!call(k_HeapAlloc,h,0,HEAP_ARENA_BYTES));
        assert(call(k_HeapDestroy,h) && !heap_owns(fresh));
    }
    assert(call(k_HeapAlloc,proc,0,HEAP_ARENA_BYTES)==HEAP_BASE);
#else
    assert(call(k_HeapSize,b,0,moved)==520 && call(k_HeapFree,b,0,moved));
    assert(call(k_HeapDestroy,b) && heap_owns(q));
#endif
}
