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
