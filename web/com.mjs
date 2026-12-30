// One instance per virtual process. The scheduler supplies the current
// guest thread ID on every call, including switches on a shared JS worker.
// Only the classic single-threaded apartment API is exposed here.
export function coreSta(currentThread) {
    const counts=new Map()
    function CoInitialize(reserved) {
        if(reserved!==0)return 0x80070057
        const id=currentThread(), depth=counts.get(id)??0
        counts.set(id,depth+1)
        return depth?1:0
    }
    function CoUninitialize() {
        const id=currentThread(), depth=counts.get(id)
        if(!depth)throw Error('unbalanced guest CoUninitialize')
        if(depth===1)counts.delete(id)
        else counts.set(id,depth-1)
    }
    return {CoInitialize,CoUninitialize}
}

// One identity per guest pointer. Allocation and vtables belong to the adapter.
export function coreCom({guest,span,put,interfaces}){
    const objects=new Map()
    function register(ptr,type,run){
        if(!span(ptr,4)||objects.has(ptr))throw Error('invalid COM allocation')
        objects.set(ptr,{refs:1,type,run})
    }
    function live(ptr){
        const obj=objects.get(ptr)
        if(!obj||!Number.isInteger(obj.refs)||obj.refs<=0)throw Error('invalid COM receiver')
        return obj
    }
    function retain(ptr){
        const obj=live(ptr)
        if(obj.refs>=0xffffffff)throw Error('COM reference overflow')
        return ++obj.refs
    }
    function drop(ptr){
        const obj=live(ptr)
        if(--obj.refs)return obj.refs
        objects.delete(ptr)
        obj.dispose?.()
        return 0
    }
    function query(ptr,iid,out){
        let type=live(ptr).type
        if(!span(out,4))return 0x80004003
        if(!span(iid,16)){put(out,0);return 0x80004003}
        // Read the complete IID before writing a potentially overlapping result.
        const guid=Array.from(guest.subarray(iid,iid+16),v=>v.toString(16).padStart(2,'0')).join('')
        const seen=new Set()
        while(type&&!seen.has(type)){
            seen.add(type)
            const spec=interfaces[type]
            if(spec?.[0]===guid){retain(ptr);put(out,ptr);return 0}
            type=spec?.[1]
        }
        put(out,0)
        return 0x80004002
    }
    function replace(map,key,entry,old=map.get(key)){
        const changed=old?.ref!==entry.ref
        if(changed&&entry.ref)retain(entry.ref)
        // Finalizers may synchronously replace this slot again.
        map.set(key,entry)
        if(changed&&old?.ref)drop(old.ref)
    }
    return {objects,register,retain,drop,query,replace}
}
