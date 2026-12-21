// Generated Kernel32 handlers with the kit's real x86 register and memory ABI.
#include "imports.h"
#include <atomic>
#include <cassert>
#include <cstdio>
#include <mutex>
#include <thread>
#include <vector>

alignas(16) static uint8_t arena[4096];
uint8_t *g_mem=arena;
uint32_t g_watch_len,g_watch_base,g_dirty_count;
RecompDirty g_dirty[RECOMP_DIRTY_SLOTS];
void recomp_watch_hit(uint32_t,uint32_t,uint64_t){assert(false);}
struct GuestThread { uint32_t tls; };
GuestThread main_thread{256}, worker{512};
thread_local GuestThread *t_me=&main_thread;
constexpr uint32_t ERROR_NOT_ENOUGH_MEMORY_=8;
static std::atomic<int> phase{0};
GuestThread *cur_thread(){
    // Stop allocation after reservation but before cross-thread clearing.
    if(phase==1){
        phase=2;
        while(phase!=3) std::this_thread::yield();
    }
    return t_me;
}
uint32_t cur_tls_base(){return t_me->tls;}
auto &threads(){
    static std::vector<GuestThread*> all{&main_thread,&worker};
    return all;
}
#include "tls.inc"

static uint32_t call(void (*fn)(X86*),uint32_t slot=0,uint32_t value=0,bool fast=false){
    X86 c{};
    const unsigned sp=t_me==&worker?2048:1024;
    for(unsigned i=1;i<8;++i)c.r[i]=0xfeed0000+i;
    c.r[R_ESP]=sp;
    wr32(sp,0x401234);wr32(sp+4,slot);wr32(sp+8,value);
    if(fast && fn==k_TlsGetValue){
        if(!kf_TlsGetValue(&c))fn(&c);
    }else if(fast && fn==k_TlsSetValue){
        if(!kf_TlsSetValue(&c))fn(&c);
    }else fn(&c);
    assert(rd32(sp)==0x401234 && rd32(sp+4)==slot && rd32(sp+8)==value);
    for(unsigned i=1;i<8;++i)assert(c.r[i]==(i==R_ESP?sp:0xfeed0000+i));
    return c.r[R_EAX];
}

// Each host thread owns its actual thread_local error cell. Hand off only
// after inspecting both guest arrays to avoid reading concurrently with free.
static void shared_steps(bool fast){
    std::atomic<unsigned> turn{0};
    auto execute=[&](unsigned tid){
        t_me=tid==1?&main_thread:&worker;
        if(tid==2)assert(call(k_GetLastError)==0);
        assert(call(k_SetLastError,0xffffffffu)==0);
        assert(call(k_GetLastError)==0xffffffffu);
        assert(call(k_SetLastError,90+tid)==0);
        unsigned step=0;
        auto check=[&](unsigned owner,void (*fn)(X86*),uint32_t slot,uint32_t value,
                       uint32_t expected,uint32_t error,uint32_t main_value,uint32_t worker_value){
            if(tid==owner){
                while(turn.load()!=step)std::this_thread::yield();
                assert(call(fn,slot,value,fast)==expected);
                assert(call(k_GetLastError)==error && get_last_error()==error);
                assert(rd32(main_thread.tls)==main_value && rd32(worker.tls)==worker_value);
                ++turn;
            }
            ++step;
        };
#define TLS_STEP(owner,op,...) check(owner,k_Tls##op,__VA_ARGS__);
#include "tls_steps.inc"
#undef TLS_STEP
        assert(step>0);
    };
    std::thread peer(execute,2);
    execute(1);
    peer.join();
}

int main(){
    static_assert(TLS_SLOTS==64);
    for(bool fast:{false,true}){
        shared_steps(fast);
        for(unsigned i=0;i<TLS_SLOTS;++i)assert(call(k_TlsAlloc)==i);
        assert(call(k_TlsAlloc)==0xffffffffu && get_last_error()==8);
        for(auto t:{&main_thread,&worker}){
            t_me=t;
            set_last_error(99);
            assert(call(k_TlsSetValue,1,t->tls,fast)==1 && get_last_error()==99);
            assert(call(k_TlsGetValue,1,0,fast)==t->tls && !get_last_error());
        }
        assert(rd32(main_thread.tls+4)==256 && rd32(worker.tls+4)==512);
        t_me=&main_thread;
        assert(call(k_TlsFree,1)==1 && !rd32(260) && !rd32(516));
        for(auto slot:{1u,64u,0xffffffffu}){
            for(auto fn:{k_TlsFree,k_TlsSetValue,k_TlsGetValue}){
                set_last_error(99);
                assert(!call(fn,slot,42,fast) && get_last_error()==87);
            }
        }
        assert(call(k_TlsAlloc)==1);
        assert(!call(k_TlsGetValue,1,0,fast) && !get_last_error());
        for(unsigned i=0;i<TLS_SLOTS;++i)assert(call(k_TlsFree,i)==1);
    }
    phase=1;
    set_last_error(91);
    std::thread other([]{
        t_me=&worker;
        set_last_error(92);
        X86 c{};
        c.r[R_ESP]=2048;c.r[R_EAX]=88;
        wr32(2052,0);wr32(2056,77);
        while(phase!=2)std::this_thread::yield();
        assert(!kf_TlsGetValue(&c) && !kf_TlsSetValue(&c));
        assert(c.r[R_EAX]==88 && get_last_error()==92 && !rd32(worker.tls));
        phase=3;
        assert(call(k_TlsSetValue,0,77,true)==1 && get_last_error()==92);
        assert(call(k_TlsGetValue,0,0,true)==77 && !get_last_error());
    });
    assert(call(k_TlsAlloc)==0);
    other.join();
    assert(get_last_error()==91 && !rd32(main_thread.tls) && rd32(worker.tls)==77);
    assert(call(k_TlsFree,0)==1 && !rd32(worker.tls));
    std::puts("TLS allocation, fallback, reuse and thread isolation OK");
}
