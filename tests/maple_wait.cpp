// Execute the pinned and generated scheduler functions against identical guest
// state. Only host scheduling, guest memory, and the clock are test doubles.
#include <cassert>
#include <atomic>
#include <cstdint>
#include <map>
#include <string>
#include <mutex>
#include <vector>
#include <cstdio>
#include "../runtime/wait.hpp"

#include "objects.inc"
enum Kind { W_NONE, W_OBJECTS, W_CRITSEC };
struct GuestThread {
    uint32_t id;
    bool blocked{}, wait_all{}, has_deadline{};
    Kind wait_kind{};
    uint32_t wait_h[64]{}, wait_n{}, wait_result{}, wait_cs{};
    double deadline{};
    uint32_t handle{};
    bool spawned{};
    int32_t suspend_count{};
};
constexpr unsigned R_EAX=0;
struct X86 { uint32_t args[7], r[8]; };
constexpr unsigned ERROR_FILE_NOT_FOUND_=2, ERROR_ALREADY_EXISTS_=183, ERROR_SUCCESS_=0;
void os_fd_close(int){ assert(false); }
std::string gm_str(unsigned p,unsigned=0){ return p ? std::to_string(p) : ""; }
std::string gm_wstr(unsigned p){ return gm_str(p); }
constexpr unsigned ERROR_INVALID_HANDLE_=6, MAXIMUM_WAIT_OBJECTS_=64;
std::map<uint32_t,HObj> table;
auto &handles(){ return table; }
uint32_t g_process_heap, g_next_handle=4, last_error, output, notifications;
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
void set_eax(X86 *c,unsigned n){ c->r[R_EAX]=n; }
unsigned arg(X86 *c,unsigned i){ return c->args[i]; }
uint32_t ids[2];
bool gm_valid(unsigned p,unsigned n){ return ((p==42 || p==43) && n==2) || (p==16 && n==4) || (p==32 && n==8); }
unsigned rd32(unsigned p){ assert(p==32 || p==36); return ids[(p-32)/4]; }
void wr32(unsigned p,unsigned n){ assert(gm_valid(p,4)); output=n; }
static unsigned yields, close_at_yield, finish_at_yield;
void guest_yield(){
    ++yields;
    if(close_at_yield)table.erase(close_at_yield);
    if(finish_at_yield)table.at(finish_at_yield).exit_code=61;
}
#define LOGV(...)
#define LOGW(...)
#ifdef CANDIDATE
constexpr unsigned STILL_ACTIVE_=259,ERROR_NOT_ENOUGH_MEMORY_=8;
void sched_notify_all_locked(){++notifications;}
void run_thread_body(X86 *,unsigned){assert(false);}
unsigned thread_stack_bytes(unsigned n){return n;}
const char *recomp_env(const char *){return nullptr;}
bool thread_spawn(unsigned,unsigned){return false;}
#include "candidate.inc"
#else
#include "reference.inc"
#endif

unsigned call(void (*fn)(X86*),unsigned a,unsigned b=0,unsigned c=0,unsigned d=0){
    X86 cpu{{a,b,c,d},{777}};
    last_error=123;
    fn(&cpu);
    return cpu.r[R_EAX];
}
unsigned wait(GuestThread &t,unsigned h,unsigned other=0,bool all=false,unsigned timeout=0){
    unsigned ids[]{h,other};
    active=&t;
    auto result=sched_wait_objects(ids,other?2:1,all,timeout);
    active=&owner;
    return result;
}
int main(){
    // The adapters receive already decoded guest names. Compare the public
    // wait handlers on identical inputs before testing intentional changes.
    auto e=handle_new(H_EVENT), m=handle_new(H_MUTEX);
    ids[0]=e;
    ids[1]=m;
    auto trace=[](unsigned value){
        std::printf("%u %u %u %u %u\n",value,last_error,ids[0],ids[1],cur_thread_id());
        return value;
    };
    assert(trace(call(k_WaitForSingleObject,e,0))==258 && last_error==123);
    assert(call(k_SetEvent,e) && trace(call(k_WaitForSingleObject,e,0))==0);
    assert(!table[e].signalled && last_error==123);
    assert(trace(call(k_WaitForMultipleObjects,2,32,0,0))==1);
    assert(call(k_ReleaseMutex,m));
    assert(trace(call(k_WaitForMultipleObjects,2,32,1,0))==258 && !table[m].owner_tid);
    assert(call(k_SetEvent,e));
    assert(trace(call(k_WaitForMultipleObjects,2,32,1,0))==0 && !table[e].signalled);
    assert(call(k_ReleaseMutex,m));
    assert(trace(call(k_WaitForSingleObject,999,0))==UINT32_MAX && last_error==6);
    assert(trace(call(k_WaitForMultipleObjects,2,36,1,0))==UINT32_MAX && last_error==87);
    assert(!call(open_mutex_ansi,0,0,42) && last_error==2);
    auto s=call(k_CreateSemaphoreA,0,1,2);
    active=&first;
    ids[0]=s;
    ids[1]=e;
    assert(trace(call(k_WaitForMultipleObjects,2,32,1,25))==999 && table[s].count==1);
    active=&second;
    assert(trace(call(k_WaitForSingleObject,e,25))==999);
    active=&owner;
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
    g_process_heap=handle_new(H_HEAP);
    const auto private_heap=call(k_HeapCreate,0,4096,0);
    const auto search=handle_new(H_FIND), mapping=handle_new(H_MAPPING);
    assert(private_heap!=g_process_heap && call(k_GetProcessHeap,0)==g_process_heap);
#ifdef CANDIDATE
    assert(!call(k_HeapDestroy,g_process_heap) && last_error==6);
    assert(call(k_GetProcessHeap,0)==g_process_heap && handle_get(g_process_heap,H_HEAP));
    auto signal=call(k_CreateEventA,0,0,1,0);
    for(auto h:{g_process_heap,private_heap,search,mapping}){
        if(h!=mapping) assert(!call(k_CloseHandle,h) && last_error==6 && handle_any(h));
        assert(call(k_WaitForSingleObject,h,0)==UINT32_MAX && last_error==6);
        ids[0]=signal;
        ids[1]=h;
        for(unsigned all:{0u,1u}){
            assert(call(k_WaitForMultipleObjects,2,32,all,0)==UINT32_MAX && last_error==6);
            assert(handle_get(signal,H_EVENT)->signalled);
        }
    }
    assert(!call(k_FindClose,private_heap) && !call(k_HeapDestroy,search));
    assert(call(k_CloseHandle,signal) && call(k_FindClose,search));
    assert(call(k_HeapDestroy,private_heap) && !call(k_HeapDestroy,private_heap));
#else
    assert(call(k_CloseHandle,private_heap) && call(k_CloseHandle,search));
    assert(call(k_HeapDestroy,g_process_heap) && !handle_any(g_process_heap));
#endif
    assert(call(k_CloseHandle,mapping) && !call(k_CloseHandle,mapping));
    auto original=call(k_CreateEventA,0,0,0,42);
    auto alias=call(k_CreateEventW,0,1,1,42);
    assert(last_error==183 && wait(owner,alias)==258);
#ifdef CANDIDATE
    const auto size=table.size();
    assert(!call(open_mutex_ansi,0,0,42) && last_error==6);
    assert(original!=alias && handle_any(original)==handle_any(alias));
    assert(!call(k_CreateSemaphoreA,0,1,2,42) && last_error==6);
    assert(wait(first,alias,0,false,20)==999);
    assert(call(k_SetEvent,original) && !first.blocked && wait(owner,original)==258);
    assert(call(k_SetEvent,alias) && wait(owner,original,alias,true)==258);
    assert(wait(owner,original)==0);
    assert(call(k_CloseHandle,original) && !call(k_CloseHandle,original) && last_error==6);
    assert(!call(k_SetEvent,original) && last_error==6);
    assert(!call(k_HeapDestroy,alias) && last_error==6);
    assert(!call(k_FindClose,alias) && last_error==6);
    auto heap=handle_new(H_HEAP), find=handle_new(H_FIND);
    assert(!call(k_HeapDestroy,find) && !call(k_FindClose,heap));
    assert(call(k_HeapDestroy,heap) && !call(k_HeapDestroy,heap) && last_error==6);
    assert(call(k_FindClose,find) && !call(k_FindClose,find) && last_error==6);
    auto third=call(k_CreateEventA,0,1,1,42);
    assert(last_error==183 && third!=original && third!=alias);
    assert(call(k_SetEvent,alias) && wait(owner,third)==0);
    assert(call(k_CloseHandle,alias) && call(k_CloseHandle,third) && table.size()==size-2);
    auto sem=call(k_CreateSemaphoreA,0,1,3,42);
    assert(sem && !last_error);
    auto other=call(k_CreateSemaphoreA,0,0,1,42);
    assert(last_error==183 && other!=sem);
    assert(wait(first,sem,other,true,20)==999 && table[sem].count==1);
    assert(call(k_ReleaseSemaphore,other,1,16) && output==1);
    assert(!first.blocked && !first.wait_result && !table[sem].count);
    assert(call(k_CloseHandle,other) && call(k_CloseHandle,sem));
    auto lock=call(k_CreateMutexA,0,1,42);
    auto peer=call(open_mutex_ansi,0,0,42);
    assert(!last_error && peer);
    assert(peer!=lock && wait(second,peer)==258);
    assert(call(k_CloseHandle,lock) && call(k_ReleaseMutex,peer));
    assert(wait(second,peer)==0 && call(k_CloseHandle,peer));
    assert(table.size()==size-2);
#else
    assert(original==alias && call(k_CloseHandle,original) && call(k_SetEvent,original));
    assert(call(k_CloseHandle,alias));
#endif
    ids[0]=e;ids[1]=m;
    auto thread=handle_new(H_THREAD);
    table.at(thread).exit_code=259;
    assert(call(k_GetExitCodeThread,thread,16) && output==259 && last_error==123 && yields==1);
    assert(trace(wait(owner,thread))==258);
#ifdef CANDIDATE
    for(auto bad:{0u,17u,UINT32_MAX}){
        assert(!call(k_GetExitCodeThread,thread,bad) && last_error==998 && output==259 && yields==1);
    }
#endif
    finish_at_yield=thread;
    assert(call(k_GetExitCodeThread,thread,16) && output==61 && last_error==123 && yields==2);
    assert(trace(wait(owner,thread))==0);
    finish_at_yield=0;
    close_at_yield=thread;
    output=55;
    assert(!call(k_GetExitCodeThread,thread,16) && last_error==6 && output==55 && yields==3);
    assert(!call(k_GetExitCodeThread,thread,16) && last_error==6 && yields==3);
#ifdef CANDIDATE
    const auto before=table.size();
    auto open_event=[](unsigned name){return call(k_OpenEventW,0x1f0003,0,name);};
    assert(!open_event(0) && last_error==87);
    assert(!open_event(UINT32_MAX) && last_error==87);
    assert(!open_event(42) && last_error==2);
    auto another=call(k_CreateMutexA,0,0,43);
    assert(!open_event(43) && last_error==6 && table.at(another).references==1);
    assert(call(k_CloseHandle,another));
    auto created=call(k_CreateEventA,0,0,0,42);
    auto opened=open_event(42);
    assert(opened && opened!=created && !last_error && table.at(created).references==2);
    assert(call(k_CloseHandle,created) && !call(k_CloseHandle,created));
    auto later=open_event(42);
    assert(later && later!=opened && later!=created);
    assert(wait(first,opened,0,false,100)==999);
    assert(call(k_SetEvent,later) && !first.blocked && !first.wait_result);
    assert(wait(owner,opened)==258);
    assert(call(k_CloseHandle,later) && call(k_CloseHandle,opened));
    assert(!open_event(42) && last_error==2 && table.size()==before);
    close_at_yield=0;
    auto duplicate=[](unsigned src,unsigned flags=2,unsigned dest=16,unsigned proc=UINT32_MAX){
        X86 cpu{{proc,src,UINT32_MAX,dest,0,0,flags},{777}};
        last_error=123;
        output=0xbaad;
        duplicate_current_thread(&cpu);
        if(!cpu.r[0]){
            assert(output==0xbaad);
            return 0u;
        }
        assert(cpu.r[0]==1 && last_error==123 && output!=src && handle_any(output));
        return output;
    };
    constexpr unsigned self=0xfffffffeu;
    assert(!duplicate(self,0) && last_error==87);
    assert(!duplicate(self,2,17) && last_error==87);
    assert(!duplicate(self,2,16,0) && last_error==87);
    auto main1=duplicate(self),main2=duplicate(self);
    assert(main1!=main2 && handle_any(main1)==handle_any(main2));
    assert(core_priority_target(main2) && wait(owner,main2)==258);
    assert(call(k_CloseHandle,main1) && !duplicate(main1) && last_error==6);
    assert(core_priority_target(main2) && call(k_CloseHandle,main2) && table.size()==before);

    // A failed spawn must give its unpublished handle back to the table.
    assert(!call(k_CreateThread,0,0,0x3456,0) && last_error==8 && table.size()==before);
    auto child=handle_new(H_THREAD);
    owner.handle=child;
    owner.spawned=true;
    table.at(child).core_running=true;
    table.at(child).thread_start=0x123456;
    table.at(child).exit_code=259;
    auto copy=duplicate(child);
    assert(copy && call(k_CloseHandle,child) && !handle_any(child));
    assert(core_worker_object(child)->thread_start==0x123456);
    active=&first;
    assert(call(k_SuspendThread,child)==UINT32_MAX && last_error==6);
    assert(call(k_SuspendThread,copy)==0 && call(k_SuspendThread,copy)==1);
    assert(call(set_media_thread_priority,copy,0));
    assert(!call(set_media_thread_priority,copy,1) && last_error==5);
    auto next=duplicate(copy,3);
    assert(next && !handle_any(copy) && core_priority_target(next));
    assert(call(k_ResumeThread,copy)==UINT32_MAX && last_error==6);
    assert(call(k_ResumeThread,next)==2 && handle_any(next)->thread_suspended);
    assert(call(k_ResumeThread,next)==1 && !handle_any(next)->thread_suspended);
    assert(!owner.suspend_count);
    active=&owner;
    assert(handle_any(next)->references==1 && wait(first,next)==258);
    assert(call(k_CloseHandle,next) && !handle_any(next));
    // The executing worker can still duplicate its own pseudo-handle.
    auto recovered=duplicate(self);
    assert(recovered && core_root(recovered)==child);
    owner.handle=0;
    owner.spawned=false;
    core_finish_worker(child,259,true);
    assert(!core_priority_target(recovered) && wait(first,recovered)==0);
    assert(!call(set_media_thread_priority,recovered,0) && last_error==6);
    assert(call(k_GetExitCodeThread,recovered,16) && output==259);
    assert(call(k_CloseHandle,recovered) && !core_worker_object(child));
    assert(!call(k_CloseHandle,recovered) && last_error==6);
    auto orphan=handle_new(H_THREAD);
    table.at(orphan).core_running=true;
    assert(call(k_CloseHandle,orphan) && core_worker_object(orphan));
    core_finish_worker(orphan,0,false);
    assert(!core_worker_object(orphan));
    for(auto kind:{H_MUTEX,H_EVENT,H_SEM}){
        auto original=handle_new(kind),copy=duplicate(original),third=duplicate(copy);
        assert(handle_any(third)->references==3 && call(k_CloseHandle,original));
        assert(handle_any(copy)==handle_any(third) && handle_any(third)->references==2);
        if(kind==H_MUTEX){
            assert(wait(owner,copy)==0 && wait(owner,third)==0);
            assert(call(k_ReleaseMutex,copy) && wait(first,third)==258 && call(k_ReleaseMutex,third));
        }else if(kind==H_EVENT){
            assert(call(k_SetEvent,copy) && wait(first,third)==0 && wait(first,copy)==258);
        }else{
            handle_any(copy)->count=1;
            assert(wait(first,third)==0 && wait(first,copy)==258);
        }
        assert(call(k_CloseHandle,third) && call(k_CloseHandle,copy));
        assert(!table.count(original));
    }
    // Reverse arrival distinguishes Maple's scheduler table order from FIFO.
    // Each signal belongs to exactly one waiter, even if immediately reset.
    auto ready=call(k_CreateEventA,0,0,0);
    auto mirror=duplicate(ready);
    assert(wait(second,ready,0,false,100)==999);
    assert(wait(first,mirror,0,false,100)==999);
    assert(call(k_SetEvent,ready) && call(k_ResetEvent,mirror));
    assert(!first.blocked && first.wait_result==0 && second.blocked);
    assert(wait(owner,ready)==258);
    assert(call(k_SetEvent,mirror) && !second.blocked && second.wait_result==0);
    assert(call(k_CloseHandle,ready) && call(k_CloseHandle,mirror));
    auto token=call(k_CreateSemaphoreA,0,0,2);
    assert(wait(second,token,0,false,100)==999 && wait(first,token,0,false,100)==999);
    assert(call(k_ReleaseSemaphore,token,1,16) && output==0);
    assert(!first.blocked && first.wait_result==0 && second.blocked && !table.at(token).count);
    assert(call(k_ReleaseSemaphore,token,1,16) && !second.blocked && second.wait_result==0);
    assert(call(k_CloseHandle,token));
    assert(table.size()==before);
#endif
}
