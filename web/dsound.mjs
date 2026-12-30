// 32-bit DirectSound PCM buffers and optional legacy 3D capability queries.
// The output consumer advances playback by pulling stereo frames.
import {coreCom} from './com.mjs'

const invalid=0x80070057,nomem=0x8007000e,unsupported=0x80004001,aggregation=0x80040110
const controlUnavailable=0x8878001e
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
    const voices=new Set()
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
    // Secondary PCM buffers expose only the requested controls.
    // The decoder writes directly into guest storage, including wrapped locks.
    function secondary(self,desc,out,flags){
        const size=get(desc+8),ptr=get(desc+16)
        if(get(desc)!==20||get(desc+12)||!span(ptr,18)||size<4||size>0xfffffff)return invalid
        const format=pcm(ptr)
        if(!format)return badFormat
        if(size%format.align)return invalid
        const p=create('IDirectSoundBuffer',21)
        if(!p)return nomem
        const samples=alloc(size)
        if(!samples){
            com.drop(p)
            return nomem
        }
        if(!span(samples,size))throw Error('invalid DirectSound sample allocation')
        guest.fill(format.bits===8?128:0,samples,samples+size)
        com.retain(self)
        const b=com.objects.get(p)
        Object.assign(b,{owner:self,flags,size,format,samples,volume:0,pan:0,frequency:format.rate,lock:null,
                         position:0,phase:0,outputRate:0,loop:false,left:1,right:1})
        b.dispose=()=>{
            voices.delete(b)
            release(samples)
            release(p)
            com.drop(self)
        }
        put(out,p)
        return 0
    }
    function control(self,key,value,low,high){
        const b=com.objects.get(self)
        if(!b?.samples||value<low||value>high)return invalid
        b[key]=value
        if(key!=='frequency'){
            const gain=b.volume===-10000?0:10**(b.volume/2000)
            const side=Math.abs(b.pan)===10000?0:10**(-Math.abs(b.pan)/2000)
            b.left=b.pan>0?gain*side:gain
            b.right=b.pan<0?gain*side:gain
        }
        return 0
    }
    function GetVolume(self,out){
        const b=com.objects.get(self)
        if(!b?.samples||!out||!span(out,4))return invalid
        if(!(b.flags&0x80))return controlUnavailable
        put(out,b.volume)
        return 0
    }
    const SetVolume=(self,v)=>control(self,'volume',v|0,-10000,0)
    function SetPan(self,v){
        const b=com.objects.get(self)
        if(b?.samples&&!(b.flags&0x40))return controlUnavailable
        return control(self,'pan',v|0,-10000,10000)
    }
    function SetFrequency(self,v){
        const b=com.objects.get(self)
        if(!b?.samples)return invalid
        if(!(b.flags&0x20))return controlUnavailable
        if(!v){
            b.frequency=b.format.rate
            return 0
        }
        return control(self,'frequency',v,100,100000)
    }
    function GetBufferCaps(self,out){
        const b=com.objects.get(self)
        if(!b?.samples||!span(out,20)||get(out)!==20)return invalid
        put(out+4,b.flags|8) // DSBCAPS_LOCSOFTWARE
        put(out+8,b.size)
        put(out+12,0)
        put(out+16,0)
        return 0
    }
    function GetCurrentPosition(self,play,write){
        const b=com.objects.get(self)
        if(!b?.samples||(!play&&!write)||(play&&!span(play,4))||(write&&!span(write,4)))return invalid
        // The synchronous mixer owns no queued hardware frames. Both
        // cursors advance only as render consumes source samples.
        if(play)put(play,b.position)
        if(write)put(write,b.position)
        return 0
    }
    function SetCurrentPosition(self,pos){
        const b=com.objects.get(self)
        if(!b?.samples||pos<0||pos>=b.size||pos%b.format.align)return invalid
        b.position=pos
        b.phase=0
        return 0
    }
    function Play(self,reserved,priority,flags){
        const b=com.objects.get(self)
        if(!b?.samples||reserved||priority||flags&~1)return invalid
        b.loop=!!flags
        voices.add(b)
        return 0
    }
    function Stop(self){
        const b=com.objects.get(self)
        if(!b?.samples)return invalid
        voices.delete(b)
        return 0
    }
    function GetStatus(self,out){
        const b=com.objects.get(self)
        if(!b?.samples||!span(out,4))return invalid
        put(out,voices.has(b)?(b.loop?5:1):0)
        return 0
    }
    // One consumer owns the clock. Keep a fractional source frame across
    // quanta so small reads do not drift. Never resample from wall time.
    function render(left,right,rate){
        if(!(left instanceof Float32Array)||!(right instanceof Float32Array)||left===right||
           left.length!==right.length||!Number.isSafeInteger(rate)||rate<=0||rate>1000000)
            throw RangeError('invalid DirectSound output')
        left.fill(0)
        right.fill(0)
        for(const b of voices){
            const {align,bits,channels}=b.format
            const scale=bits===16?1/32768:1/128
            const base=b.samples,end=base+b.size
            let at=base+b.position,phase=b.phase
            if(b.outputRate&&b.outputRate!==rate)phase=Math.floor(phase*rate/b.outputRate)
            for(let i=0;i<left.length;i++){
                let next=at+align
                if(next===end)next=b.loop?base:at
                const fraction=phase/rate
                let a=bits===16?view.getInt16(at,true):guest[at]-128
                let c=bits===16?view.getInt16(next,true):guest[next]-128
                const l=(a+(c-a)*fraction)*scale
                left[i]+=l*b.left
                if(channels===1)right[i]+=l*b.right
                else{
                    a=bits===16?view.getInt16(at+2,true):guest[at+1]-128
                    c=bits===16?view.getInt16(next+2,true):guest[next+1]-128
                    right[i]+=(a+(c-a)*fraction)*scale*b.right
                }
                phase+=b.frequency
                if(phase>=rate){
                    const advance=Math.floor(phase/rate)
                    phase-=advance*rate
                    at+=advance*align
                    if(at>=end){
                        if(b.loop)at=base+(at-base)%b.size
                        else{
                            voices.delete(b)
                            at=base
                            phase=0
                            break
                        }
                    }
                }
            }
            b.outputRate=rate
            b.position=at-base
            b.phase=phase
        }
        for(let i=0;i<left.length;i++){
            left[i]=Math.max(-1,Math.min(1,left[i]))
            right[i]=Math.max(-1,Math.min(1,right[i]))
        }
    }
    function Lock(self,offset,count,ptr1,len1,ptr2,len2,flags){
        const b=com.objects.get(self)
        if(!b?.samples||b.lock||!span(ptr1,4)||!span(len1,4)||
           (ptr2||len2)&&(!span(ptr2,4)||!span(len2,4)))return invalid
        if(flags===2){
            offset=0
            count=b.size
        }else if(flags===1){
            // DSBLOCK_FROMWRITECURSOR ignores offset. Match GetCurrentPosition.
            offset=b.position
        }else if(flags)return unsupported
        if(offset<0||offset>=b.size||count<=0||count>b.size)return invalid
        const first=Math.min(count,b.size-offset),second=count-first
        if(second&&!ptr2)return invalid
        const region={ptr1:b.samples+offset,len1:first,ptr2:second?b.samples:0,len2:second}
        put(ptr1,region.ptr1)
        put(len1,first)
        if(ptr2){
            put(ptr2,region.ptr2)
            put(len2,second)
        }
        b.lock=region
        return 0
    }
    function Unlock(self,ptr1,len1,ptr2,len2){
        const b=com.objects.get(self),r=b?.lock
        if(!r||r.ptr1!==ptr1||r.ptr2!==ptr2||len1<0||len1>r.len1||len2<0||len2>r.len2)return invalid
        b.lock=null
        return 0
    }
    function CreateSoundBuffer(self,desc,out,outer){
        const d=device(self)
        if(!d||!span(out,4))return invalid
        put(out,0)
        if(outer)return aggregation
        if(!span(desc,20)||![20,36].includes(get(desc))||!span(desc,get(desc)))return invalid
        const flags=get(desc+4)
        // GETCURRENTPOSITION2 uses the same consumed-frame cursor in this synchronous mixer.
        if(flags===0xe0||flags===0x10080)return secondary(self,desc,out,flags)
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
            GetVolume,SetVolume,SetPan,SetFrequency,Lock,Unlock,GetBufferCaps,GetCurrentPosition,SetCurrentPosition,Play,Stop,GetStatus,render,
            objects:com.objects,QueryInterface,QuerySupport,AddRef:com.retain,Release:com.drop}
}
