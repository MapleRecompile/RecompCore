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

// A null high pointer selects the signed 32-bit distance form.
export function coreSeek(file,low,high,origin){
    if(!file?.f)return {error:6}
    if(![0,1,2].includes(origin))return {error:87}
    const base=origin===2?file.f.size:origin===1?file.pos:0
    const distance=high==null?(low|0):(high|0)*4294967296+(low>>>0)
    if(!Number.isSafeInteger(distance))return {error:87}
    const pos=base+distance
    if(pos<0)return {error:131}
    if(!Number.isSafeInteger(pos) || (high==null && pos>0xffffffff))return {error:87}
    return {pos}
}

export function coreRegString(bytes,type,data,size,{get,put,guest}){
    if(data&&!size)return 87
    const required=bytes.length+1,capacity=size&&get(size)
    if(type)put(type,1)
    if(size)put(size,required)
    if(data){
        if(capacity<required)return 234
        if(data+required>guest.length)return 998
        guest.set(bytes,data)
        guest[data+bytes.length]=0
    }
    return 0
}

export class CoreApartments {
    constructor(){this.threads=new Map()}
    init(id,flags){
        if(flags&~14)return 0x80070057
        const mode=flags&2, prior=this.threads.get(id)
        if(prior){
            if(prior.mode!==mode)return 0x80010106
            prior.refs++
            return 1
        }
        this.threads.set(id,{mode,refs:1})
        return 0
    }
    uninit(id){
        const prior=this.threads.get(id)
        if(prior && !--prior.refs)this.threads.delete(id)
    }
    exit(id){this.threads.delete(id)}
}

export function coreAllocBstr(guest,alloc,src,chars){
    if(chars>0x7ffffffc||chars<0)return 0
    const n=chars*2
    if(src && src+n>guest.length)return 0
    const raw=alloc(n+6)
    if(!raw)return 0
    new DataView(guest.buffer,guest.byteOffset,guest.length).setUint32(raw,n,true)
    if(src)guest.copyWithin(raw+4,src,src+n)
    else guest.fill(0,raw+4,raw+4+n)
    guest.fill(0,raw+4+n,raw+6+n)
    return raw+4
}

export function coreClearVariant(guest,p,release){
    const view=new DataView(guest.buffer,guest.byteOffset,guest.length)
    const type=view.getUint16(p,true)
    // By-reference variants borrow their pointee.
    if(type===8){
        const bstr=view.getUint32(p+8,true)
        if(bstr)release(bstr-4)
    }else if(!(type&0x4000) && ![0,1,2,3,4,5,6,7,10,11,14,16,17,18,19,20,21,22,23].includes(type)){
        return 0x80020008
    }
    guest.fill(0,p,p+16)
    return 0
}
