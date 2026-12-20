export function signal(h,id){
    if(h.kind==='thread')return h.done?0:undefined
    if(h.kind==='CreateEventA'){
        if(!h.signaled)return
        if(!h.manual)h.signaled=false
        return 0
    }
    if(h.kind==='CreateMutexA'){
        if(h.locked&&h.owner!==id)return
        h.owner=id;h.locked++;return 0
    }
    throw Error('unexpected wait object')
}
