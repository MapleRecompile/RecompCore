#pragma once
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <map>
#include <iterator>
#include <deque>
#include <mutex>
#include <vector>

// One XP guest, independent of host PIDs and OS handles. No lock may span a
// call into the scheduler, especially the nonlocal process exit path.
namespace recompcore::process {
struct Handle { uint32_t access; bool inherit; };
struct Completion {
    uint32_t bytes, key, overlapped;
};
struct Port {
    std::deque<Completion> pending;
    std::vector<uint32_t> sleepers;
};
struct State {
    std::mutex lock;
    std::map<uint32_t,Handle> handles;
    uint32_t next=0x57000000;
    std::vector<uint32_t> handlers;
    bool ignore_ctrl_c=false;
    std::map<uint32_t,Port> ports;
    std::map<uint32_t,Completion> delivered;
    uint32_t next_port=0x58000000;

    uint32_t create_port(){
        std::lock_guard guard(lock);
        if(next_port>=0x59000000)return 0;
        ports.try_emplace(next_port);
        return next_port++;
    }

    unsigned post(uint32_t id,Completion packet){
        std::lock_guard guard(lock);
        auto it=ports.find(id);
        if(it==ports.end())return 6;
        auto &port=it->second;
        // A woken waiter owns its packet even if another thread polls first.
        while(!port.sleepers.empty()){
            auto event=port.sleepers.back();
            port.sleepers.pop_back();
            if(!win32_signal_event(event,false))continue;
            delivered.emplace(event,packet);
            return 0;
        }
        port.pending.push_back(packet);
        return 0;
    }

    unsigned dequeue(uint32_t id,uint32_t ms,Completion &packet){
        uint32_t event;
        {
            std::lock_guard guard(lock);
            auto it=ports.find(id);
            if(it==ports.end())return 6;
            auto &port=it->second;
            if(!port.pending.empty()){
                packet=port.pending.front();
                port.pending.pop_front();
                return 0;
            }
            if(!ms)return 258;
            event=win32_create_event(false,false);
            if(!event)return 8;
            port.sleepers.push_back(event);
        }
        // Only the scheduler may park a guest. Never retain a port reference
        // across this boundary: a peer can post or close the port meanwhile.
        auto result=guest_wait_objects(&event,1,false,ms);
        std::lock_guard guard(lock);
        win32_close_handle(event);
        auto ready=delivered.find(event);
        if(ready!=delivered.end()){
            packet=ready->second;
            delivered.erase(ready);
            return 0;
        }
        auto it=ports.find(id);
        if(it==ports.end())return 735; // ERROR_ABANDONED_WAIT_0
        std::erase(it->second.sleepers,event);
        return result==258?258:6;
    }

    uint32_t open(uint32_t access,bool inherit) {
        std::lock_guard guard(lock);
        if(next>=0x58000000)return 0;
        handles.emplace(next,Handle{access,inherit});
        return next++;
    }
    bool close(uint32_t h) {
        std::lock_guard guard(lock);
        auto it=ports.find(h);
        if(it==ports.end())return handles.erase(h)!=0;
        for(auto event:it->second.sleepers)win32_signal_event(event,false);
        ports.erase(it);
        return true;
    }
    unsigned check(uint32_t h,uint32_t need) {
        if(h==0xffffffffu)return 0;
        std::lock_guard guard(lock);
        const auto it=handles.find(h);
        if(it==handles.end())return 6;
        return (it->second.access&need)==need?0:5;
    }
    unsigned control(uint32_t callback,bool add) {
        std::lock_guard guard(lock);
        if(!callback)ignore_ctrl_c=add;
        else if(add)handlers.push_back(callback);
        else{
            const auto it=std::find(handlers.rbegin(),handlers.rend(),callback);
            if(it==handlers.rend())return 87;
            handlers.erase(std::prev(it.base()));
        }
        return 0;
    }
};
}

static recompcore::process::State guest_process;

static void guest_process_failure(X86 *c,unsigned code){
    set_last_error(code);
    set_eax(c,0);
}

// The cooperative guest runs one thread at a time. Only manually posted
// packets are supported. No file object is silently associated with a port.
static void create_guest_port(X86 *c){
    if(arg(c,0)!=UINT32_MAX)return guest_process_failure(c,50);
    if(arg(c,1))return guest_process_failure(c,87);
    auto id=guest_process.create_port();
    if(!id)return guest_process_failure(c,8);
    set_eax(c,id);
}

static void post_guest_completion(X86 *c){
    if(auto error=guest_process.post(arg(c,0),{arg(c,1),arg(c,2),arg(c,3)}))
        return guest_process_failure(c,error);
    set_eax(c,1);
}

static void get_guest_completion(X86 *c){
    auto bytes=arg(c,1),key=arg(c,2),ov=arg(c,3);
    for(auto p:{bytes,key,ov})
        if(!p||!gm_valid(p,4))return guest_process_failure(c,998);
    recompcore::process::Completion packet{};
    if(auto error=guest_process.dequeue(arg(c,0),arg(c,4),packet)){
        wr32(ov,0);
        return guest_process_failure(c,error);
    }
    wr32(bytes,packet.bytes);
    wr32(key,packet.key);
    wr32(ov,packet.overlapped);
    set_eax(c,1);
}

static void open_guest_process(X86 *c){
    // The pinned kernel32_wide.cpp GetCurrentProcessId returns 1.
    if(arg(c,2)!=1)return guest_process_failure(c,87);
    const auto id=guest_process.open(arg(c,0),arg(c,1)!=0);
    if(!id)return guest_process_failure(c,8);
    set_eax(c,id);
}

static void guest_process_status(X86 *c){
    if(auto error=guest_process.check(arg(c,0),0x400))return guest_process_failure(c,error);
    const auto out=arg(c,1);
    if(!out||!gm_valid(out,4))return guest_process_failure(c,998);
    wr32(out,259);
    set_eax(c,1);
}

static void guest_console_handler(X86 *c){
    if(auto error=guest_process.control(arg(c,0),arg(c,1)!=0))return guest_process_failure(c,error);
    set_eax(c,1);
}

// Use the original runtime entry, not the replacement trampoline. The
// runtime owns the existing worker exit request and process landing pad.
static void invoke_guest_exit(X86 *c,const char *name,unsigned width,uint32_t first){
    for(size_t i=0;i<g_kernel32_shim_count;i++){
        const auto &shim=g_kernel32_shims[i];
        if(shim.name&&std::strcmp(shim.name,name)==0&&shim.argc_stdcall==width&&shim.fn){
            const auto slot=c->r[R_ESP]+4,saved=rd32(slot);
            wr32(slot,first);
            shim.fn(c);
            wr32(slot,saved);
            return;
        }
    }
    guest_process_failure(c,120);
}

static void end_guest_process(X86 *c){
    if(auto error=guest_process.check(arg(c,0),1))return guest_process_failure(c,error);
    invoke_guest_exit(c,"TerminateProcess",2,arg(c,0));
}

static void end_current_guest_worker(X86 *c){
    // Only an executing worker owns its unwind point. The kit's main-thread
    // ExitThread fallback exits the entire process, so reject that path.
    const auto h=arg(c,0);
    if(h!=0xfffffffeu)return guest_process_failure(c,guest_runtime_thread_alive(h)?50:6);
    if(guest_current_thread_id()<=1)return guest_process_failure(c,50);
    invoke_guest_exit(c,"ExitThread",1,arg(c,1));
}

// Offline UI follows the kit's default-button policy without opening a host
// dialog. The caller must still supply readable, terminated guest strings.
static bool guest_dialog_string(uint32_t p,bool wide){
    if(!p)return true;
    const unsigned unit=wide?2:1;
    for(unsigned i=0;i<65536;i++){
        if(!gm_valid(p,unit))return false;
        if(!(wide?rd16(p):rd8(p)))return true;
        p+=unit;
    }
    return false;
}

static void guest_dialog(X86 *c,bool wide){
    if(!guest_dialog_string(arg(c,1),wide)||!guest_dialog_string(arg(c,2),wide))
        return guest_process_failure(c,998);
    static constexpr unsigned buttons[][3]={{1},{1,2},{3,4,5},{6,7,2},{6,7},{4,2},{2,10,11}};
    const auto flags=arg(c,3),type=flags&15,choice=(flags>>8)&15;
    const auto &row=buttons[type<7?type:0];
    set_eax(c,choice<3&&row[choice]?row[choice]:row[0]);
}

static void guest_dialog_ansi(X86 *c){guest_dialog(c,false);}
static void guest_dialog_wide(X86 *c){guest_dialog(c,true);}

static void guest_fatal_exit(X86 *c){
    // The headless profile acknowledges the fatal dialog and reports an
    // unsuccessful guest exit. Never use the message pointer as an exit code.
    const auto message=arg(c,1);
    if(message&&guest_dialog_string(message,false))
        std::fprintf(stderr,"Guest FatalAppExitA: %.1024s\n",reinterpret_cast<const char*>(g_mem+message));
    invoke_guest_exit(c,"ExitProcess",1,1);
}
