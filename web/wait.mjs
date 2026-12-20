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

// Complete a cooperative guest task at a dispatch boundary. A wait or an
// outstanding handle may still reference the signaled thread after removal.
export function finishGuestThread(tasks,current,task,code,cleanup){
    if(task?.kind!=='thread')return 6
    if(task.done)return 5
    const slot=tasks.indexOf(task)
    if(slot<0)return 6
    if(slot===0)return 50 // the host owns the main guest entry
    cleanup?.(task.id)
    task.wait=null
    task.suspended=0
    task.saved=task.local=null
    task.code=code>>>0
    task.done=true
    // schedule() needs the current slot to choose its next peer fairly.
    if(task!==current)tasks.splice(slot,1)
    return 0
}
