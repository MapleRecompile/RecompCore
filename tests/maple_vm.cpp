// Build with the actual private heap and configured kernel entry points.
#define VM_FIXTURE
#include "maple_heap.cpp"
#define LOGV(...)
constexpr uint32_t GUEST_SIZE=HEAP_LIMIT;
#include "vm.inc"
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
    assert(heap_check().empty() && g_total_allocs==g_total_frees);
    std::printf("%zu VM steps\n",sizeof steps/sizeof *steps);
}
