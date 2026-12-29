// Win32 fixed local pointers and movable global blocks on a shared guest heap.
// This subset supports non-empty process allocations and in-process locks.
// Clipboard ownership, discardable blocks and cross-process sharing are separate.
export function coreGlobalMemory(heaps,next,error){
    let heap=0
    const locals=new Set(), blocks=new Map(), handles=new Map()
    function fail(code){error(code);return 0}
    function allocate(flags,bytes){
        if(!bytes)return fail(87)
        if(!heap)heap=heaps.create(0,0,0)
        return heap?heaps.allocate(heap,flags&64?8:0,bytes):0
    }
    function LocalAlloc(flags,bytes){
        if(flags&~64)return fail(87)
        const ptr=allocate(flags,bytes)
        if(ptr)locals.add(ptr)
        return ptr
    }
    function LocalReAlloc(ptr,bytes,flags){
        if(!locals.has(ptr))return fail(6)
        if(!bytes||flags&~66)return fail(87)
        const changed=heaps.resize(heap,(flags&2?0:16)|(flags&64?8:0),ptr,bytes)
        if(changed){locals.delete(ptr);locals.add(changed)}
        return changed
    }
    function LocalFree(ptr){
        if(!ptr)return 0
        if(!locals.has(ptr)){error(6);return ptr}
        if(!heaps.free(heap,0,ptr))return ptr
        locals.delete(ptr)
        return 0
    }
    function GlobalAlloc(flags,bytes){
        // GMEM_SHARE is ignored on Win32. Require GMEM_MOVEABLE here.
        if(!(flags&2)||flags&~0x2042)return fail(87)
        const ptr=allocate(flags,bytes)
        if(!ptr)return 0
        const handle=next()
        if(!handle||blocks.has(handle))throw Error('invalid global handle')
        blocks.set(handle,{ptr,locks:0})
        handles.set(ptr,handle)
        return handle
    }
    function GlobalHandle(ptr){return handles.get(ptr)??fail(6)}
    function GlobalLock(handle){
        const block=blocks.get(handle)
        if(!block)return fail(6)
        if(block.locks===255)return fail(212)
        block.locks++
        return block.ptr
    }
    function GlobalUnlock(handle){
        const block=blocks.get(handle)
        if(!block)return fail(6)
        if(!block.locks)return fail(158)
        if(--block.locks)return 1
        error(0)
        return 0
    }
    function GlobalReAlloc(handle,bytes,flags){
        const block=blocks.get(handle)
        if(!block)return fail(6)
        if(!bytes||flags&~0x2042)return fail(87)
        const mode=(block.locks||!(flags&2)?16:0)|(flags&64?8:0)
        const ptr=heaps.resize(heap,mode,block.ptr,bytes)
        if(!ptr)return 0
        handles.delete(block.ptr)
        block.ptr=ptr
        handles.set(ptr,handle)
        return handle
    }
    function GlobalFree(handle){
        if(!handle)return 0
        const block=blocks.get(handle)
        if(!block){error(6);return handle}
        if(!heaps.free(heap,0,block.ptr))return handle
        handles.delete(block.ptr)
        blocks.delete(handle)
        return 0
    }
    return {LocalAlloc,LocalReAlloc,LocalFree,GlobalAlloc,GlobalReAlloc,GlobalHandle,
            GlobalLock,GlobalUnlock,GlobalFree}
}
