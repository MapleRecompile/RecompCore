// Build with the actual private heap and configured kernel entry points.
#define VM_FIXTURE
#include "maple_heap.cpp"
#define LOGV(...)
constexpr uint32_t GUEST_SIZE=HEAP_LIMIT;
constexpr uint32_t STACK_LIMIT=0x800,STACK_TOP=0x1000;
static uint32_t loader_image_base(){return 0;}
static uint32_t loader_image_limit(){return 0;}
struct LoaderModule { uint32_t base,size; };
static const LoaderModule *loader_module(unsigned){return nullptr;}
static bool gm_valid(unsigned p,unsigned n){return p && p<GUEST_SIZE && n<=GUEST_SIZE-p;}
static void wr32(uint32_t p,uint32_t value){std::memcpy(g_mem+p,&value,4);}
static uint32_t rd32(uint32_t p){uint32_t n;std::memcpy(&n,g_mem+p,4);return n;}
#include "vm.inc"

static void attributes(){
    const uint32_t cases[][14]={
#include "vm-attributes.inc"
    };
    constexpr unsigned out=513,base=65536;
    void (*const handlers[])(X86*)={k_VirtualAlloc,k_VirtualFree,k_VirtualQuery,k_VirtualProtect};
    for(const auto &s:cases){
        std::memset(g_mem+out-1,0xab,30);
        auto result=call(handlers[s[0]],s[1],s[2],s[3],s[4]);
        assert(result==s[5] && last_error==s[6]);
        assert(g_mem[out-1]==0xab && g_mem[out+28]==0xab);
        for(unsigned i=0;i<7;++i)assert(rd32(out+4*i)==s[7+i]);
        if(s[0]==0 && !s[1]){
            // A query in the surrounding heap must stop at the reservation.
            assert(call(k_VirtualQuery,base-1,out,28)==28 && rd32(out+12)==4096);
            assert(call(k_VirtualQueryEx,0xffffffff,base,out,28)==28 && rd32(out+16)==0x2000);
        }
    }
    assert(vm_regions().empty() && !heap_owns(base));
    assert(call(k_VirtualQuery,base,out,28)==28 && rd32(out+4)==HEAP_BASE);
    assert(rd32(out+12)==HEAP_LIMIT-base && rd32(out+20)==4);
    std::printf("%zu VM attribute steps\n",sizeof cases/sizeof *cases);
}
int main(){
    heap_reset();
    constexpr uint32_t base=65536;
    const uint32_t steps[][14]={
#include "vm-steps.inc"
    };
    for(const auto &s:steps){
        auto result=call(s[0]?k_VirtualAlloc:k_VirtualFree,s[1],s[2],s[3],s[4]);
        assert(result==s[5] && last_error==s[6]);
        assert(vm_regions().size()==(s[7]?1:0));
        if(!s[7]){
            assert(!heap_owns(base));
            continue;
        }
        const auto &region=vm_regions().at(base);
        assert(heap_owns(base) && region.size==s[7] && region.pages.size()==region.size/4096);
        for(unsigned i=0;i<region.pages.size();++i){
            assert(region.pages[i]==s[8+2*i]);
            auto p=g_mem+base+i*4096;
            for(unsigned j=0;j<4096;++j)assert(p[j]==s[9+2*i]);
            std::memset(p,31+i,4096);
        }
    }
    attributes();
    assert(heap_check().empty() && g_total_allocs==g_total_frees);
    std::printf("%zu VM steps\n",sizeof steps/sizeof *steps);
}
