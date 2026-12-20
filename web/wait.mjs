export function signal(h,id){
    if(h.kind==='thread')return h.done?0:undefined
    if(h.kind==='CreateEventA'){
        if(!h.signaled)return
        if(!h.manual)h.signaled=false
        return 0
    }
    if(h.kind==='CreateMutexA'){
        if(h.locked&&h.owner!==id)return
        h.owner=id;h.locked++
        if(h.abandoned){h.abandoned=false;return 128}
        return 0
    }
    if(h.kind==='CreateSemaphoreA'){
        if(!h.count)return
        h.count--;return 0
    }
    throw Error('unexpected wait object')
}

// Hold the guest turn for the entire transaction. The wait-all probe runs
// against snapshots so an unavailable later object cannot consume a signal.
export function signalMany(objects,id,all){
    if(!all){
        for(const [i,h] of objects.entries()){
            const result=signal(h,id)
            if(result!==undefined)return result+i
        }
        return
    }
    const staged=new Map()
    let result=0
    for(const h of objects){
        if(!staged.has(h))staged.set(h,{...h})
        const status=signal(staged.get(h),id)
        if(status===undefined)return
        result|=status
    }
    for(const [h,next] of staged)if(h.kind!=='thread')Object.assign(h,next)
    return result
}

export function waitable(object){
    return ['thread','CreateEventA','CreateMutexA','CreateSemaphoreA'].includes(object?.kind)
}
