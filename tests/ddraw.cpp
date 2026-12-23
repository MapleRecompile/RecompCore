#include "guest_ddraw.hpp"
#include <cassert>
#include <set>
using namespace guest_ddraw;
struct Heap {
    unsigned char bytes[4096]{};
    U next=128;
    std::set<U> live;
    U alloc(U n){
        if(n>sizeof bytes-next)return 0;
        U p=next;next+=n;live.insert(p);return p;
    }
    void free(U p){assert(live.erase(p)==1);}
    unsigned char *ptr(U p,U n){assert(p&&p<=sizeof bytes-n);return bytes+p;}
};
int main(){
    Heap heap;
    Surfaces pool(heap);
    auto fmt=Format::rgb565;
    assert(!pool.create(4,UINT32_MAX,UINT32_MAX,fmt));
    assert(!pool.create(4,200,200,fmt)&&heap.live.empty());
    U id=pool.create(4,3,2,fmt),out;
    assert(id&&heap.bytes[id]==4);
    U iid[4]={0,0,0xc0,0x46000000};
    assert(!pool.query(id,iid,out)&&out==id);
    iid[0]=9;
    assert(pool.query(id,iid,out)==no_interface&&!out);
    assert(pool.release(id)==1);
    U desc=heap.alloc(108), args[]={id,0,desc,1,0};
    heap.bytes[desc]=108;
    assert(!pool.invoke(25,args,5)&&heap.bytes[desc+16]==8);
    assert(!pool.invoke(32,args,2)&&pool.invoke(5,args,5)==unsupported);
    heap.free(desc);
    U d[27]={108};
    assert(pool.lock(id,{0,0,4,1},d)==invalid);
    assert(!pool.lock(id,{1,1,3,2},d)&&d[4]==8&&d[23]==0x7e0);
    U p=d[9];heap.bytes[p]=37;
    assert(pool.lock(id,{0,0,1,1},d)==busy);
    assert(pool.unlock(id,p+2)==invalid&&!pool.unlock(id,p));
    assert(pool.unlock(id,0)==not_locked);
    assert(!pool.lock(id,{0,0,3,2},d)&&d[9]+10==p&&heap.bytes[p]==37);
    assert(!pool.unlock(id,0)&&!pool.release(id)&&!pool.get(id)&&heap.live.empty());
}
