#include <initializer_list>
#include <atomic>
#include <cassert>
#include <cstdint>

struct X86 { uint32_t args[2], eax; };
struct Thread { uint32_t tls; } thread{4}, *t_me=&thread;
constexpr unsigned TLS_SLOTS=64;
uint32_t memory[256], last_error;
uint32_t arg(X86 *c,int n){return c->args[n];}
void set_eax(X86 *c,uint32_t n){c->eax=n;}
void set_last_error(uint32_t n){last_error=n;}
uint32_t cur_tls_base(){return t_me->tls;}
uint32_t rd32(uint32_t p){return memory[p/4];}
void wr32(uint32_t p,uint32_t v){memory[p/4]=v;}
#include "tls.inc"

int main(){
    X86 cpu{};
    g_tls_used[1]=true;
    for(bool fast:{false,true}){
        for(unsigned slot:{1u,2u,64u,0xffffffffu}){
            cpu.args[0]=slot;
            cpu.args[1]=42;
            bool valid=slot==1;
            last_error=99;
            if(!fast||!kf_TlsSetValue(&cpu)) k_TlsSetValue(&cpu);
            assert(cpu.eax==valid && last_error==(valid?99:87));
            last_error=99;
            if(!fast||!kf_TlsGetValue(&cpu)) k_TlsGetValue(&cpu);
            assert(cpu.eax==(valid?42:0) && last_error==(valid?0:87));
        }
        thread.tls=512;
        cpu.args[0]=1;
        last_error=99;
        if(!fast||!kf_TlsGetValue(&cpu)) k_TlsGetValue(&cpu);
        assert(!cpu.eax && !last_error);
        thread.tls=4;
    }
}
