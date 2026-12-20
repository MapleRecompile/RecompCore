#include <cstddef>
#include <cassert>
#include "x86.h"
static_assert(sizeof(void*) == 4 && offsetof(X86,eip)==32 && offsetof(X86,st)==72);
static unsigned char arena[4096];
uint8_t *g_mem=arena;
uint32_t g_watch_base, g_watch_len, g_dirty_count;
RecompDirty g_dirty[RECOMP_DIRTY_SLOTS];
void recomp_watch_hit(uint32_t,uint32_t,uint64_t){assert(false);}
const int recomp_resumable_stacks=1;
static int returns;
void recomp_callback_return(X86*){++returns;}
int main(){
    X86 c{};
    c.fpu_tag=0xffff;
    wr32(513,0x89abcdef);
    assert(rd32(513)==0x89abcdef && rd16(514)==0xabcd);
    c.r[R_EAX]=0xffffffffu;
    mul32(&c,2);
    assert(c.r[R_EDX]==1 && c.r[R_EAX]==0xfffffffeu && c.eflags_cf && c.eflags_of);
    fpush(&c,-0.0);
    fpush(&c,1.5);
    assert(fpop(&c)==1.5 && signbit(fpop(&c)) && !c.fpu_top);
    xmm_set_f32(&c,0,0.125f);
    assert(xmm_f32(&c,0)==0.125f);
    c.eip=512;
    recomp_return(&c);
    assert(!returns);
    c.eip=GUEST_RETURN_SENTINEL;
    recomp_return(&c);
    assert(returns==1);
}
