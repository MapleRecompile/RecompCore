#define GUEST_SIZE 1048576u
#include "imports.h"
#include "memory.h"
#include <algorithm>
#include <cassert>
#include <cstring>
#include <deque>
#include <map>
#include <string>
#include <set>
using U=uint32_t;
alignas(16) static uint8_t arena[GUEST_SIZE];
uint8_t *g_mem=arena;
U g_watch_len,g_watch_base,g_dirty_count;
RecompDirty g_dirty[RECOMP_DIRTY_SLOTS];
void recomp_watch_hit(U,U,uint64_t){assert(false);}
static U cursor=4096,g_iat_patched,g_iat_data;
static uint64_t epoch=1;
static std::map<U,U> sizes;
static bool exhausted;
uint64_t mem_generation(){return epoch;}
bool heap_owns(U p){return sizes.count(p);}
U heap_alloc(U n,bool zero,U align){
    if(exhausted)return 0;
    U p=(cursor+align-1)&~(align-1);
    assert(gm_valid(p,n)&&zero);
    memset(g_mem+p,0,n);sizes[p]=n;cursor=p+n;
    return p;
}
#undef LOGV
#undef LOGW
#define LOGV(...) ((void)0)
#define LOGW(...) ((void)0)
static void os_fd_close(int){assert(false);}
namespace crt {
constexpr U EBADF_=9;
static U error;
static void set_errno(X86*,U value){error=value;}
static void range(U p,U n){assert(p&&gm_valid(p,n));}
}
#include "slot-bodies.inc"

int main(){
    startup(false);
    assert(!bind_slot("msvcrt.dll","_adjust_fdiv",128));
    startup(true);crt::install();
    assert(!bind_slot("msvcrt.dll","_iob",128));
    exhausted=true;
    assert(!bind_slot("msvcr71.dll","_iob",128)&&!rd32(128));
    exhausted=false;
    X86 c{};
    for(U run=0;run<2;++run){
        assert(bind_slot("MSVCR71.dll","_iob",128));
        U table=rd32(128);
        assert(table&&sizes.at(table)==640);
        assert(bind_slot("msvcr71.dll","_iob",132)&&rd32(132)==table);
        crt::iob_(&c);assert(c.r[R_EAX]==table);
        for(U i=0;i<3;i++){
            U p=table+32*i;
            assert(rd32(p+12)==(i?2:1)&&rd32(p+16)==i);
            auto f=crt::stream(&c,p);
            assert(f&&f->host==int(i)&&!f->owned);
        }
        for(U i=96;i<640;i++)assert(!rd8(table+i));
        assert(!crt::stream(&c,table+96)&&crt::error==9);
        assert(bind_slot("MSVCRT.dll","_adjust_fdiv",136));
        assert(bind_slot("msvcr71.dll","_adjust_fdiv",140));
        U a=rd32(136),b=rd32(140);
        assert(a!=b&&sizes.at(a)==4&&sizes.at(b)==4&&!rd32(a)&&!rd32(b));
        wr32(a,17);wr32(b,23);
        assert(bind_slot("msvcrt.dll","_adjust_fdiv",144)&&rd32(144)==a&&rd32(a)==17&&rd32(b)==23);
        wr8(table+639,0xee);
        ++epoch;sizes.clear();
        assert(!imports_data_address("msvcr71.dll","_iob"));
    }
    assert(g_iat_patched==10&&g_iat_data==10);
    crt::iob_(&c);
    assert(sizes.at(c.r[R_EAX])==96&&crt::stream(&c,c.r[R_EAX]+64)->host==2);
}
