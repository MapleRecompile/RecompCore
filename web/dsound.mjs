// 32-bit DirectSound device and primary PCM negotiation. No Web Audio
// unlock, secondary mixing, or clock is required at device creation.
import {coreCom} from './com.mjs'

const invalid=0x80070057,nomem=0x8007000e,unsupported=0x80004001,aggregation=0x80040110
const badFormat=0x88780064,priorityNeeded=0x88780046
const interfaces={
    IUnknown:['0000000000000000c000000000000046'],
    IDirectSound:['83fa9a278149ce11a5210020af0be560','IUnknown'],
    IDirectSoundBuffer:['85fa9a278149ce11a5210020af0be560','IUnknown']
}

export function coreDirectSound({guest,span,alloc,release,method,windowExists}){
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
    function CreateSoundBuffer(self,desc,out,outer){
        const d=device(self)
        if(!d||!span(out,4))return invalid
        put(out,0)
        if(outer)return aggregation
        if(!span(desc,20)||![20,36].includes(get(desc))||!span(desc,get(desc)))return invalid
        const flags=get(desc+4)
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
        const word=i=>view.getUint16(ptr+i,true)
        const channels=word(2),rate=get(ptr+4),bytesPerSecond=get(ptr+8),align=word(12),bits=word(14)
        if(word(0)!==1||word(16)||![1,2].includes(channels)||![8,16].includes(bits)||
           !rate||align!==channels*bits/8||bytesPerSecond!==rate*align)return badFormat
        b.format=Object.freeze({channels,rate,bytesPerSecond,align,bits})
        return 0
    }
    return {DirectSoundCreate,SetCooperativeLevel,GetCaps,CreateSoundBuffer,SetFormat,
            objects:com.objects,QueryInterface:com.query,AddRef:com.retain,Release:com.drop}
}
