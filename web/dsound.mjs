// 32-bit DirectSound device, primary PCM negotiation and optional legacy
// 3D buffer capability queries. No playback or mixer clock is started here.
import {coreCom} from './com.mjs'

const invalid=0x80070057,nomem=0x8007000e,unsupported=0x80004001,aggregation=0x80040110
const badFormat=0x88780064,priorityNeeded=0x88780046
const propertyIID=[0x30,0xac,0xef,0x31,0x5c,0x51,0xd0,0x11,0xa9,0xaa,0,0xaa,0,0x61,0xbe,0x93]
const interfaces={
    IUnknown:['0000000000000000c000000000000046'],
    IDirectSound:['83fa9a278149ce11a5210020af0be560','IUnknown'],
    IDirectSoundBuffer:['85fa9a278149ce11a5210020af0be560','IUnknown']
}

export function coreDirectSound({guest,span,alloc,release,method,windowExists,exposePropertySet=false}){
    const view=new DataView(guest.buffer,guest.byteOffset,guest.byteLength)
    const get=p=>view.getUint32(p,true),put=(p,n)=>view.setUint32(p,n,true)
    const com=coreCom({guest,span,put,interfaces})
    const device=p=>com.objects.get(p)?.type==='IDirectSound'?com.objects.get(p):undefined
    function create(type,count){
        const size=4*(1+count)
        const p=alloc(size)
        if(!p)return 0
        if(!span(p,size))throw Error('invalid DirectSound allocation')
        put(p,p+4)
        // The consumer assigns only the ordinals with audited entry points.
        for(let i=0;i<count;i++)put(p+4+4*i,method(type,i)??0)
        com.register(p,type)
        com.objects.get(p).dispose=()=>release(p)
        return p
    }
    function DirectSoundCreate(guid,out,outer){
        if(!span(out,4))return invalid
        put(out,0)
        if(outer)return aggregation
        if(guid)return unsupported
        const ptr=create('IDirectSound',11)
        if(!ptr)return nomem
        const d=device(ptr)
        d.hwnd=d.level=d.primary=0
        put(out,ptr)
        return 0
    }
    function SetCooperativeLevel(self,hwnd,level){
        const d=device(self)
        if(!d||!windowExists(hwnd)||level<1||level>4)return invalid
        // EXCLUSIVE also allows SetFormat. The virtual device is scoped to
        // this process. WRITEPRIMARY requires direct output buffer access.
        if(level===4)return unsupported
        d.hwnd=hwnd
        d.level=level
        return 0
    }
    function GetCaps(self,out){
        if(!device(self)||!span(out,96)||get(out)!==96)return invalid
        // One virtual primary, mono/stereo, 8/16 bit. No hardware voices.
        guest.fill(0,out+4,out+96)
        put(out+4,0xf)
        put(out+16,1)
        return 0
    }
    function pcm(ptr){
        const word=i=>view.getUint16(ptr+i,true)
        const channels=word(2),rate=get(ptr+4),bytesPerSecond=get(ptr+8),align=word(12),bits=word(14)
        if(word(0)!==1||word(16)||![1,2].includes(channels)||![8,16].includes(bits)||
           !rate||align!==channels*bits/8||bytesPerSecond!==rate*align)return null
        return Object.freeze({channels,rate,bytesPerSecond,align,bits})
    }
    // Legacy DSBCAPS_STATIC | DSBCAPS_CTRL3D. Advertise only the query
    // surface to adapters that bind its vtable. Keep the PCM descriptor
    // independent of the caller's stack, without copying sample data.
    function static3D(self,desc,out){
        const size=get(desc+8),ptr=get(desc+16)
        if(get(desc)!==20||get(desc+12)||!span(ptr,18)||size<4||size>0xfffffff)return invalid
        const format=pcm(ptr)
        if(!format||format.channels!==1)return badFormat
        if(size%format.align)return invalid
        const p=create('IDirectSoundBuffer',21)
        if(!p)return nomem
        com.retain(self)
        const b=com.objects.get(p)
        Object.assign(b,{owner:self,flags:0x12,size,format,properties:0})
        b.dispose=()=>{
            release(p)
            com.drop(self)
        }
        put(out,p)
        return 0
    }
    function CreateSoundBuffer(self,desc,out,outer){
        const d=device(self)
        if(!d||!span(out,4))return invalid
        put(out,0)
        if(outer)return aggregation
        if(!span(desc,20)||![20,36].includes(get(desc))||!span(desc,get(desc)))return invalid
        const flags=get(desc+4)
        if(flags===0x12&&exposePropertySet)return static3D(self,desc,out)
        if(flags!==1&&flags!==0x11)return unsupported
        if(get(desc+8)||get(desc+12)||get(desc+16))return invalid
        if(d.primary){
            if(com.objects.get(d.primary).flags!==flags)return invalid
            com.retain(d.primary)
            put(out,d.primary)
            return 0
        }
        const p=create('IDirectSoundBuffer',21)
        if(!p)return nomem
        com.retain(self)
        const b=com.objects.get(p)
        b.owner=self
        b.flags=flags
        b.dispose=()=>{
            d.primary=0
            release(p)
            com.drop(self)
        }
        d.primary=p
        put(out,p)
        return 0
    }
    function SetFormat(self,ptr){
        const b=com.objects.get(self),d=device(b?.owner)
        if(!d||d.primary!==self||!span(ptr,18))return invalid
        if(d.level!==2&&d.level!==3)return priorityNeeded
        const format=pcm(ptr)
        if(!format)return badFormat
        b.format=format
        return 0
    }
    function QueryInterface(self,iid,out){
        const current=com.objects.get(self)
        // Both interfaces must return the buffer's controlling IUnknown.
        const owner=current?.type==='IKsPropertySet'?current.owner:self
        const b=com.objects.get(owner)
        if(b?.properties===undefined||!span(iid,16)||!span(out,4))return com.query(owner,iid,out)
        if(!propertyIID.every((byte,i)=>guest[iid+i]===byte))return com.query(owner,iid,out)
        if(b.properties)com.retain(b.properties)
        else{
            const p=create('IKsPropertySet',6)
            if(!p){put(out,0);return nomem}
            com.retain(owner)
            b.properties=p
            const properties=com.objects.get(p)
            properties.owner=owner
            properties.dispose=()=>{
                b.properties=0
                release(p)
                com.drop(owner)
            }
        }
        put(out,b.properties)
        return 0
    }
    function QuerySupport(self,set,id,out){
        if(com.objects.get(self)?.type!=='IKsPropertySet')return invalid
        if(!span(set,16)||!span(out,4))return 0x80004003
        // This virtual device exposes no property handlers. No flags are
        // defined on failure. In particular, do not claim GET or SET access.
        return unsupported
    }
    return {DirectSoundCreate,SetCooperativeLevel,GetCaps,CreateSoundBuffer,SetFormat,
            objects:com.objects,QueryInterface,QuerySupport,AddRef:com.retain,Release:com.drop}
}
