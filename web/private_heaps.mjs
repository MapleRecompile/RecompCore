// Private Win32 heaps over a shared guest allocator. Each committed segment is
// one backing allocation. Only HeapDestroy can release it to other owners.
// The synchronous allocator requires an exclusive guest execution turn.
export function corePrivateHeaps(guest,{alloc,release},next,error){
    const heaps=new Map()
    const u32=n=>n===(n>>>0)
    const rounded=n=>Math.ceil(Math.max(1,n)/16)*16
    const pages=n=>Math.ceil(n/4096)*4096
    function fail(code){error(code);return 0}
    function grow(heap,bytes){
        const size=pages(bytes)
        if(!size||size>guest.length)return false
        let ptr
        try{ptr=alloc(size)}
        catch(e){if(!e?.message?.startsWith('heap exhausted'))throw e;return false}
        if(!ptr)return false
        if(!u32(ptr)||ptr%16||ptr>guest.length-size)throw Error('invalid heap arena')
        heap.segments.push({ptr,free:[{ptr,size}]})
        return true
    }
    function create(flags,initial,maximum){
        if(!u32(flags)||flags&~1||!u32(initial)||!u32(maximum)||maximum&&maximum<initial)
            return fail(87)
        const heap={fixed:!!maximum,segments:[],live:new Map()}
        if(!grow(heap,maximum||initial||4096))return fail(8)
        const id=next()
        if(!id||heaps.has(id))throw Error('invalid private heap handle')
        heaps.set(id,heap)
        return id
    }
    function destroy(id){
        const heap=heaps.get(id)
        if(!heap)return fail(6)
        heaps.delete(id)
        for(const segment of heap.segments)release(segment.ptr)
        return 1
    }
    function take(free,i,n){
        const span=free[i], ptr=span.ptr
        if(span.size===n)free.splice(i,1)
        else {span.ptr+=n;span.size-=n}
        return ptr
    }
    function recycle(free,ptr,size){
        let i=0
        while(i<free.length&&free[i].ptr<ptr)i++
        if(i<free.length&&ptr+size===free[i].ptr)size+=free.splice(i,1)[0].size
        if(i&&free[i-1].ptr+free[i-1].size===ptr)free[i-1].size+=size
        else free.splice(i,0,{ptr,size})
    }
    function allocate(id,flags,bytes){
        const heap=heaps.get(id)
        if(!heap||!u32(flags)||flags&~9||!u32(bytes))return fail(87)
        const n=rounded(bytes)
        let free, index
        for(const segment of heap.segments){
            index=segment.free.findIndex(span=>span.size>=n)
            if(index>=0){free=segment.free;break}
        }
        if(!free){
            if(heap.fixed||!grow(heap,n))return fail(8)
            free=heap.segments.at(-1).free
            index=0
        }
        const ptr=take(free,index,n)
        heap.live.set(ptr,{free,bytes})
        if(flags&8)guest.fill(0,ptr,ptr+bytes)
        return ptr
    }
    function free(id,flags,ptr){
        const heap=heaps.get(id), block=heap?.live.get(ptr)
        if(!block||!u32(flags)||flags&~1)return fail(87)
        heap.live.delete(ptr)
        recycle(block.free,ptr,rounded(block.bytes))
        return 1
    }
    function resize(id,flags,ptr,bytes){
        const block=heaps.get(id)?.live.get(ptr)
        if(!block||!u32(flags)||flags&~0x19||!u32(bytes))return fail(87)
        const prev=rounded(block.bytes),n=rounded(bytes)
        if(n>prev){
            const i=block.free.findIndex(s=>s.ptr===ptr+prev&&s.size>=n-prev)
            if(i<0){
                if(flags&16)return fail(8)
                const dst=allocate(id,flags,bytes)
                if(!dst)return 0
                guest.copyWithin(dst,ptr,ptr+block.bytes)
                free(id,0,ptr)
                return dst
            }
            take(block.free,i,n-prev)
        }else if(n<prev)recycle(block.free,ptr+n,prev-n)
        if(bytes>block.bytes&&flags&8)guest.fill(0,ptr+block.bytes,ptr+bytes)
        block.bytes=bytes
        return ptr
    }
    function size(id,flags,ptr){
        const block=heaps.get(id)?.live.get(ptr)
        if(!block||!u32(flags)||flags&~1){error(87);return 0xffffffff}
        return block.bytes
    }
    return {create,destroy,allocate,resize,free,size}
}
