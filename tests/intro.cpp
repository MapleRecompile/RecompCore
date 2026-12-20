// Isolate the actual ReMaple guest entry and join with deterministic wait results.
#include "imports.h"
#include <atomic>
#include <cassert>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <vector>

#define V083_LOGIN_WARMUP 1
enum class LoadState { pending,ready };
struct Manager { unsigned slot; LoadState state=LoadState::pending; };
Manager skills{11},quest{22};
std::atomic<bool> v083_preloading;
bool v083_loader,inside;
struct {unsigned count;double longest,occupied;unsigned over;} occupancy;
void v083_slice_resume(){assert(!inside);inside=true;}
void v083_slice_pause(){assert(inside);inside=false;}
void s5_read_wz_manager(X86*,unsigned);
static void s6_join_intro_wz(X86*);
unsigned last_error,waits,polls,closes;
unsigned get_last_error(){return last_error;}
void set_last_error(unsigned n){last_error=n;}
namespace checked_opcodes {X86 *field_main;}
bool s85_input_due(){return true;}
void s7_poll(){
    ++polls;
    checked_opcodes::field_main->r[R_ESP]=0;
    last_error=44;
}
unsigned guest_wait_objects(const unsigned *h,unsigned n,bool all,unsigned timeout){
    assert(*h==77 && n==1 && !all && timeout==5);
    assert(checked_opcodes::field_main->r[R_ESP]==1024 && last_error==9);
    return ++waits==1 ? 0x102 : 0;
}
void s5_fail_wz_initializer(X86*,const char*,unsigned){assert(false);}
uint32_t imports_resolve(const char *dll,const char *api){
    assert(!std::strcmp(dll,"kernel32.dll") && !std::strcmp(api,"CloseHandle"));
    return 66;
}
uint32_t guest_call(X86 *c,uint32_t pc,const uint32_t *args,int n){
    assert(pc==66 && n==1 && args[0]==77);
    ++closes;
    c->eip=0;
    last_error=88;
    return 1;
}
#include "intro-bodies.inc"

std::vector<unsigned> reads;
void s5_read_wz_manager(X86 *c,unsigned slot){
    assert(c==s6_intro_worker && v083_preloading.load() && inside && v083_loader);
    s6_join_intro_wz(c);
    assert(!waits && !closes);
    reads.push_back(slot);
    if(slot==quest.slot)quest.state=LoadState::ready;
}

int main(){
    X86 worker{},main{};
    intro_handle=77;
    for(bool cancel : {true,false}){
        reads.clear();
        worker.r[R_EAX]=123;
        worker.r[R_ESP]=512;
        tearing_down=cancel;
        load_intro(&worker);
        assert(!s6_intro_worker && !v083_preloading.load() && !v083_loader && !inside);
        assert(!worker.r[R_EAX] && worker.r[R_ESP]==512);
        assert(reads==(cancel ? std::vector<unsigned>{11} : std::vector<unsigned>{11,22}));
    }
    checked_opcodes::field_main=&main;
    main.eip=0x009f9b07;
    main.r[R_ESP]=1024;
    last_error=9;
    s6_join_intro_wz(&main);
    s6_join_intro_wz(&main);
    assert(waits==2 && polls==1 && closes==1 && joining && tearing_down && !intro_handle);
    assert(main.eip==0x009f9b07 && main.r[R_ESP]==1024 && last_error==9);
}
