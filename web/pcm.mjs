export function corePCM(context,b) {
    const count=b.pcm.length*8/(b.channels*b.bits)
    const data=new DataView(b.pcm.buffer,b.pcm.byteOffset,b.pcm.byteLength)
    const decoded=context.createBuffer(b.channels,count,b.rate)
    for(let c=0;c<b.channels;c++){
        const dst=decoded.getChannelData(c)
        for(let i=0,j=c;i<count;i++,j+=b.channels)
            dst[i]=b.bits===8?(b.pcm[j]-128)/128:data.getInt16(j*2,true)/32768
    }
    return decoded
}

// Guest IDs are process-local. A released context cannot become valid again
// when the single browser output device is reopened.
export function coreAudioDevice(reset){
    let next=1,device=0,context=0,current=0,error=0
    const fail=code=>{error||=code;return 0}
    return {
        fail,
        get active(){return !!current},
        valid:id=>!!device&&id===device,
        open(){
            if(device)return fail(0xa001)
            return device=next++
        },
        create(id){
            if(!device||id!==device)return fail(0xa001)
            if(context)return fail(0xa002)
            return context=next++
        },
        select(id){
            if(id&&id!==context)return fail(0xa002)
            current=id
            return 1
        },
        destroy(id){
            if(!context||id!==context)return fail(0xa002)
            current=context=0
            reset()
            return 0
        },
        close(id){
            if(!device||id!==device||context)return fail(0xa001)
            device=0
            return 1
        },
        takeError(){const code=error;error=0;return code}
    }
}

export function coreAudioSpan(guest,ptr,count,width=4){
    return Number.isInteger(count)&&count>=0&&(!count||
        Number.isInteger(ptr)&&ptr>0&&count*width<=guest.byteLength-ptr)
}

// Validate the whole guest list before changing any host objects.
export function coreAudioNames(guest,get,ptr,count,objects){
    if(count>65536||!coreAudioSpan(guest,ptr,count))return {error:0xa003}
    const ids=[]
    for(let i=0;i<count;i++){
        const id=get(ptr+i*4)
        if(!objects.has(id))return {error:0xa001}
        ids.push(id)
    }
    return {ids}
}
