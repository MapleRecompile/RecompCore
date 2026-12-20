// Execute the pinned and generated scheduler functions against identical guest
// state. Only host scheduling, guest memory, and the clock are test doubles.
#include <cassert>
#include <atomic>
#include <cstdint>
#include <map>
#include <mutex>
#include <vector>
#include <cstdio>
#include "../runtime/wait.hpp"

enum HKind { H_EVENT, H_SEM, H_MUTEX, H_THREAD };
struct HObj {
    HKind kind;
    bool signalled{}, manual_reset{}, abandoned{}, timer{}, timer_armed{};
    double timer_due{}, timer_period{};
    int32_t count{}, max_count{};
    uint32_t owner_tid{}, owner_recursion{}, exit_code{};
};
enum Kind { W_NONE, W_OBJECTS, W_CRITSEC };
struct GuestThread {
    uint32_t id;
    bool blocked{}, wait_all{}, has_deadline{};
    Kind wait_kind{};
    uint32_t wait_h[64]{}, wait_n{}, wait_result{}, wait_cs{};
    double deadline{};
};
struct X86 { uint32_t args[3], eax; };
constexpr unsigned ERROR_INVALID_HANDLE_=6, MAXIMUM_WAIT_OBJECTS_=64;
std::map<uint32_t,HObj> table;
auto &handles(){ return table; }
uint32_t g_next_handle=4, last_error, output, notifications;
GuestThread first{1}, second{2}, owner{3};
auto threads(){ return std::vector<GuestThread*>{&first,&second,&owner}; }
std::mutex g_sched_m;
std::atomic<int> g_critsec_waiters;
std::atomic<bool> g_host_signals_pending;
bool critsec_take(unsigned,unsigned){ assert(false); return false; }
bool sched_holds_baton_locked(){ return true; }
GuestThread *active=&owner;
GuestThread *cur_thread(){ return active; }
unsigned cur_thread_id(){ return active->id; }
void sched_run_checkpoint(){}
void apply_host_signals_locked(){ assert(false); }
void sched_notify_object_locked(){ ++notifications; }
double clock_value;
double sched_now(){ return clock_value; }
unsigned guest_block(const char*){ return 999; }
void set_last_error(unsigned n){ last_error=n; }
void set_eax(X86 *c,unsigned n){ c->eax=n; }
unsigned arg(X86 *c,unsigned i){ return c->args[i]; }
bool gm_valid(unsigned p,unsigned n){ return p==16 && n==4; }
void wr32(unsigned p,unsigned n){ assert(gm_valid(p,4)); output=n; }
#define LOGV(...)
#define LOGW(...)
#ifdef CANDIDATE
#include "candidate.inc"
#else
#include "reference.inc"
#endif

unsigned call(void (*fn)(X86*),unsigned a,unsigned b=0,unsigned c=0){
    X86 cpu{{a,b,c},777};
    last_error=123;
    fn(&cpu);
    return cpu.eax;
}
unsigned wait(GuestThread &t,unsigned h,unsigned other=0,bool all=false,unsigned timeout=0){
    unsigned ids[]{h,other};
    active=&t;
    auto result=sched_wait_objects(ids,other?2:1,all,timeout);
    active=&owner;
    return result;
}
int main(){
    auto e=handle_new(H_EVENT), m=handle_new(H_MUTEX);
    auto s=call(k_CreateSemaphoreA,0,1,2);
    assert(wait(first,s,e,true,25)==999 && table[s].count==1);
    assert(wait(second,e,0,false,25)==999);
    assert(call(k_SetEvent,e) && last_error==123);
    assert(call(k_ResetEvent,e));
#ifdef CANDIDATE
    assert(!first.blocked && first.wait_result==0 && !table[s].count);
    assert(second.blocked && wait(owner,e)==258);
#else
    assert(first.blocked && second.blocked && table[s].count==1);
    assert(wait(owner,s)==0);
    first.blocked=false;
#endif
    table[e].manual_reset=true;
    assert(wait(first,e,0,false,10)==999);
    assert(call(k_SetEvent,e));
#ifdef CANDIDATE
    assert(!first.blocked && !second.blocked);
    assert(!first.has_deadline && !second.has_deadline);
#endif
    assert(sched_satisfy_locked(&first) && sched_satisfy_locked(&second));
    assert(table[e].signalled && call(k_ResetEvent,e));
    assert(wait(owner,m)==0 && wait(owner,m)==0);
    assert(wait(first,e,m,false,20)==999);
    assert(call(k_ReleaseMutex,m) && table[m].owner_recursion==1 && first.blocked);
    assert(call(k_ReleaseMutex,m));
#ifdef CANDIDATE
    assert(!first.blocked && wait(owner,m)==258);
#endif
    assert(sched_satisfy_locked(&first) && first.wait_result==1 && table[m].owner_tid==1);
    assert(!call(k_ReleaseMutex,m) && last_error==288);
    release_mutexes_of_locked(1);
    assert(wait(second,e,m)==129 && wait(second,m)==0 && !table[m].abandoned);
    output=456;
    assert(!call(k_ReleaseSemaphore,s,3,16));
#ifdef CANDIDATE
    assert(output==456 && last_error==298);
    assert(!call(k_ReleaseSemaphore,s,0,16) && last_error==87);
    assert(!call(k_ReleaseSemaphore,s,UINT32_MAX,16) && last_error==87);
    assert(!call(k_ReleaseSemaphore,s,1,17) && last_error==998 && !table[s].count);
    assert(!call(k_CreateSemaphoreA,0,3,2) && last_error==87);
    assert(!call(k_CreateSemaphoreA,0,0,0) && last_error==87);
    for(auto fn:{k_SetEvent,k_ResetEvent,k_ReleaseMutex,k_ReleaseSemaphore})
        assert(!call(fn,999) && last_error==6);
    assert(wait(first,s,0,false,10)==999 && wait(second,s,0,false,15)==999);
    clock_value=0.010;
    assert(call(k_ReleaseSemaphore,s,2,16) && !output && last_error==123);
    assert(!first.blocked && first.wait_result==258);
    assert(!second.blocked && second.wait_result==0 && table[s].count==1);
    assert(!call(k_ReleaseSemaphore,s,INT32_MAX,16) && last_error==298);
    assert(wait(owner,s,s,true)==UINT32_MAX && last_error==87 && table[s].count==1);
    assert(wait(owner,s)==0 && wait(owner,s)==258);
#else
    assert(output==0 && last_error==123);
#endif
    assert(notifications);
}
