export function coreFileTime(ms) {
    return (BigInt(ms) + 11644473600000n) * 10000n
}
export function coreSeek32(file, distance, origin) {
    const pos = (origin===2 ? file.f.size : origin===1 ? file.pos : 0) + (distance|0)
    if(pos<0) throw Error('negative seek')
    return pos
}
export function coreDigit(c) { return +(c>=48 && c<=57) }
export function coreSpace(c) { return +(c===32 || c>=9 && c<=13) }

// Slot identity belongs to the process. Values belong to the current thread.
export class CoreTLS {
    constructor(thread,error){this.thread=thread;this.error=error;this.slots=new Map()}
    alloc(){
        for(let i=0;i<1088;i++)if(!this.slots.has(i)){
            this.slots.set(i,new Map())
            return i
        }
        this.error(8)
        return 0xffffffff
    }
    invalid(){this.error(87);return 0}
    free(i){return this.slots.delete(i)?1:this.invalid()}
    get(i){
        if(!this.slots.has(i))return this.invalid()
        this.error(0)
        return this.slots.get(i).get(this.thread())??0
    }
    set(i,value){
        if(!this.slots.has(i))return this.invalid()
        this.slots.get(i).set(this.thread(),value)
        return 1
    }
    exit(id){for(const slot of this.slots.values())slot.delete(id)}
}

export function coreReleaseSemaphore(h,n){
    if(h?.kind!=='CreateSemaphoreA')return 6
    if((n|0)<=0)return 87
    if(h.count+n>h.max)return 298
    h.count+=n
    return 0
}

export function coreThreadExit(handles,id){
    for(const h of handles.values()){
        if(h?.kind==='CreateMutexA' && h.owner===id && h.locked){
            h.locked=0
            h.abandoned=true
        }
    }
}
