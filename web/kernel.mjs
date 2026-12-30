// One handle namespace per guest process. The checkpoint retains the Map
// contents and next ID separately, including aliases to a shared object.
// A scheduler may swap TEB bytes at one address, or switch to another
// resident TEB. Handles and the allocation sequence belong to the process.
export function coreKernelState(view,teb){
    const handles=new Map()
    let serial=0x200
    return {
        handles,
        next:()=>serial++,
        get serial(){return serial},
        set serial(value){serial=value},
        switchTeb(address){
            if(!Number.isInteger(address)||address<0||address>view.byteLength-56)
                throw RangeError('invalid thread environment block')
            const previous=teb
            teb=address
            return previous
        },
        getLastError:()=>view.getUint32(teb+52,true),
        setLastError:code=>view.setUint32(teb+52,code,true)
    }
}

// One byte per aligned slot on pages that actually contain small objects.
// Zero means absent. Large and unaligned allocations keep the sparse map.
// The diagnostic serializer continues using the original Map format.
export function allocationSizes(){
    const pages=[],large=new Map()
    return {
        set(a,n){
            if(n<=4080&&!(a&15)){
                const page=pages[a>>>20]??=new Uint8Array(65536)
                page[(a>>>4)&65535]=n>>>4
            }else large.set(a,n)
        },
        get(a){
            const units=!(a&15)&&pages[a>>>20]?.[(a>>>4)&65535]
            return units?units*16:large.get(a)
        },
        take(a){
            const page=pages[a>>>20],slot=(a>>>4)&65535
            const units=!(a&15)&&page?.[slot]
            if(units){
                page[slot]=0
                return units*16
            }
            const size=large.get(a)
            large.delete(a)
            return size
        },
        delete(a){
            const page=pages[a>>>20],slot=(a>>>4)&65535
            if(!(a&15)&&page?.[slot])page[slot]=0
            else large.delete(a)
        },
        clear(){pages.length=0;large.clear()}
    }
}
// Keep the checkpoint Map authoritative. The small bins are references
// to its arrays and must be rebuilt after restoring a checkpoint.
export function guestHeap(capacity,save=false,{base=0x9000000,gap=0xe000000,resume=0x10000000}={}){
    // A fixed low layout can reserve the stacks and shims below a larger
    // guest arena. Do not place even part of a block in that interval.
    if(![base,gap,resume].every(n=>n>0&&n===(n>>>0)&&!(n&15))||base>gap||gap>resume)
        throw RangeError('invalid guest heap layout')
    const live=save?new Map():allocationSizes(),bins=new Map()
    // Keep normal allocation order stable across DLL startup. Superseded
    // callback arrays are free, available to the heap's fallback allocator.
    const retired=new Map()
    function retire(a){
        const size=live.get(a)
        if(!size)throw Error('invalid retired allocation')
        live.delete(a)
        retired.set(a,size)
    }
    const small=new Array(256)
    let heap=base
    function reindex(){
        small.fill(undefined)
        for(const [n,list] of bins)if(n<=4080)small[n>>>4]=list
    }
    function release(a){
        if(!a)return
        const n=save?live.get(a):live.take(a)
        if(!n)throw Error('invalid free '+hex(a))
        if(save)live.delete(a)
        recycle(a,n)
    }
    function recycle(a,n){
        let list=n<=4080?small[n>>>4]:bins.get(n)
        if(!list){
            list=[]
            bins.set(n,list)
            if(n<=4080)small[n>>>4]=list
        }
        list.push(a)
    }
    // Only enter this path when the bump allocator cannot satisfy a request.
    // Disconnect releases blocks in a different size mix from the next map.
    function splitFree(n){
        let size=Infinity,choice
        for(const [length,list] of bins){
            if(list.length&&length>=n&&length<size){size=length;choice=list}
        }
        if(!choice)return 0
        const a=choice.pop()
        if(size>n)recycle(a+n,size-n)
        live.set(a,n)
        return a
    }
    function coalesce(){
        // Merge only adjacent free ranges. Neither live guest pointers nor
        // the reserved address gap between the two arenas can move.
        const starts=new Map(),ends=new Map()
        for(const [size,list] of bins)for(const a of list){
            const b=a+size,lo=ends.get(a)??a,hi=starts.get(b)??b
            ends.delete(a)
            starts.delete(b)
            starts.set(lo,hi)
            ends.set(hi,lo)
        }
        bins.clear()
        small.fill(undefined)
        for(const [lo,hi] of starts){
            if(hi===heap)heap=lo
            else recycle(lo,hi-lo)
        }
    }
    // Commit the arena transition only when the allocation succeeds.
    function allocationBase(n){
        return heap<resume&&n>gap-heap?resume:heap
    }
    function alloc(n){
        // Bound the integer fast path before rounding, including calloc
        // products that could wrap back to a valid small allocation.
        n=(n>>>0)===n&&n<=0x3fffffff ? ((n+15)&~15)||16 : Math.ceil(Math.max(1,n)/16)*16
        const list=n<=4080?small[n>>>4]:bins.get(n)
        if(list&&list.length){
            const a=list.pop()
            live.set(a,n)
            return a
        }
        // Preserve the original stack, synthetic DLLs, TEB and import page.
        let a=allocationBase(n)
        if(n>capacity-a){
            if(!Number.isSafeInteger(n)||n>capacity)throw Error('heap exhausted '+n)
            for(const [ptr,size] of retired)recycle(ptr,size)
            retired.clear()
            const block=splitFree(n)
            if(block)return block
            coalesce()
            a=allocationBase(n)
            if(n>capacity-a){
                const merged=splitFree(n)
                if(merged)return merged
                throw Error('heap exhausted '+n)
            }
        }
        heap=a+n
        live.set(a,n)
        return a
    }
    return {live,bins,release,alloc,reindex,retired,retire,get top(){return heap},set top(value){heap=value},
        used:()=>heap-base-(heap>=resume?resume-gap:0)}
}
