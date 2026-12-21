// Run the linked client's allocator. The process heap and uncontended lock
// are local substitutes. All guest instructions must match the pinned PE.
#define GUEST_SIZE 0x1000000u
#include "seh.h"
#include "maple_client.hpp"
#include <csetjmp>
static std::jmp_buf refused;
static U limit,requested,faults,allocFaults,resizeFaults;
static bool resizing;
// Observe the real generated blocks at the guest exception dispatcher.
extern "C" int recomp_seh_raise(X86 *c,U code,U flags,U nargs,U args){
    assert(limit&&requested>limit&&!c->r[R_EAX]);
    assert(code==0xc0000005&&flags==0&&nargs==2);
    assert(args==c->r[R_ESP]-16&&rd32(args)==1&&!rd32(args+4));
    ++faults;
    ++(resizing?resizeFaults:allocFaults);
    std::longjmp(refused,1);
}
constexpr U pool=0xbf0b00;
static U cursor=0x100000,locks,frees;
static std::map<U,U> heap;
static void check_guest_state(){
    assert(!rd32(pool+4)&&!rd32(pool+8));
    for(auto [base,size]:heap)assert(rd32(base+size)==0xbadbeef);
}
void recomp_call(X86 *c,U pc){
    for(auto b:blocks)if(pc==b.pc)return b.fn(c);
    U result=0,n=0;
    switch(pc){
    case 0xbdc9d0:
        assert(c->r[1]==pool+4&&!rd32(pool+4)&&!rd32(pool+8));
        wr32(pool+4,1);wr32(pool+8,1);++locks;break;
    case 0xbf032c:result=0x123456;break;
    case 0xbf0324:{
        U size=arg(c,2);
        assert(arg(c,0)==0x123456&&!arg(c,1)&&size>=4&&size<65536);
        if(limit&&size>limit){
            requested=size;
            result=0;n=3;break;
        }
        result=cursor;cursor+=(size+31)&~15u;
        assert(cursor<0x400000&&heap.emplace(result,size).second);
        memset(g_mem+result,0xcc,size);wr32(result+size,0xbadbeef);n=3;break;
    }
    case 0xbf0328:{
        U base=arg(c,2);
        assert(arg(c,0)==0x123456&&!arg(c,1)&&heap.count(base));
        assert(rd32(base+heap.at(base))==0xbadbeef);
        memset(g_mem+base,0xdd,heap.at(base));heap.erase(base);++frees;
        n=3;result=1;break;
    }
    default:fprintf(stderr,"unhandled %x\n",pc);abort();
    }
    set_eax(c,result);c->eip=rd32(c->r[4]);c->r[4]+=4+4*n;
}
int main(){
    load_image();
    memset(g_mem+pool,0,48);
    for(U slot:{0xbdc9d0,0xbf032c,0xbf0324,0xbf0328})wr32(slot,slot);
    Entry alloc{"ZtlTaskMemAllocImp",ZtlTaskMemAllocImp};
    Entry release{"ZtlTaskMemFreeImp",ZtlTaskMemFreeImp};
    Entry resize{"ZtlTaskMemReallocImp",ZtlTaskMemReallocImp};
    // A failed initial pool expansion terminates via guest SEH. Restart the
    // isolated fixture before testing successful pool and direct allocations.
    limit=1;
    if(!setjmp(refused)){
        alloc({16});
        assert(false);
    }
    assert(faults==1&&heap.empty()&&cursor==0x100000);
    memset(g_mem+pool,0,48);
    limit=0;
    release({0});
    for(U size:{1,16,17,32,33,64,65,128}){
        U cap=size<=16?16:size<=32?32:size<=64?64:128;
        U a=alloc({size}),b=alloc({size});
        assert(a&&b&&a!=b&&rd32(a-4)==cap&&rd32(b-4)==cap);
        release({a});
        assert(alloc({size})==a);
        release({a});release({b});
    }
    assert(locks&&heap.size()==4&&!frees);
    for(U size:{16,129,257}){
        U p=resize({0,size});
        assert(p&&rd32(p-4)==size);
        for(U i=0;i<size;i++)wr8(p+i,i^0x5a);
        assert(resize({p,size})==p&&resize({p,0})==p);
        wr32(p-4,~size);
        assert(resize({p,size-1})==p);
        U q=resize({p,size+256});
        assert(q&&p!=q&&rd32(q-4)==size+256);
        for(U i=0;i<size;i++)assert(rd8(q+i)==uint8_t(i^0x5a));
        release({q});
    }
    assert(frees==5&&heap.size()==4);
    U batch[65];
    for(auto &ptr:batch)ptr=alloc({16});
    assert(heap.size()==5);
    for(U i=0;i<65;i++){
        assert(rd32(batch[i]-4)==(i==0?~16u:16u));
        for(U j=0;j<i;j++)assert(batch[i]!=batch[j]);
        release({batch[i]});
    }
    // Return NULL to the actual guest blocks for both allocation paths.
    const U old=alloc({257});
    memset(g_mem+old,0x5b,257);
    const auto prior=heap;
    const U start=cursor,releases=frees;
    for(bool grow:{false,true}){
        resizing=grow;limit=256;requested=0;
        if(!setjmp(refused)){
            if(grow)resize({old,512});
            else alloc({512});
            assert(false);
        }
        assert(requested==516&&cursor==start&&frees==releases&&heap==prior);
        assert(rd32(old-4)==257);
        for(U i=0;i<257;i++)assert(rd8(old+i)==0x5b);
        check_guest_state();
        limit=0;
    }
    assert(faults==3);
    release({old});
    // Keep SEH transfers separate from normal return counts.
    for(auto *entry:{&alloc,&release,&resize})
        printf("%s %u %u %u\n",entry->name,entry->count,entry->total,
               entry==&alloc?allocFaults:entry==&resize?resizeFaults:0u);
    free(g_mem);
}
