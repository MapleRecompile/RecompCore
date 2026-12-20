const {graphics}=await import('./bf/d3d9.mjs')
const {initialize}=await import('./bf/gpu.mjs')
const {pixels}=await import('./bf/replay.mjs')
const gpu=await initialize(document.createElement('canvas'))
const {device,resources}=gpu.executor
const create=device.createBuffer
try{
    // Enable readback on this test device only. Production buffers are write-only.
    device.createBuffer=function(desc){
        if(desc.usage&(GPUBufferUsage.VERTEX|GPUBufferUsage.INDEX))
            desc={...desc,usage:desc.usage|GPUBufferUsage.COPY_SRC}
        return create.call(this,desc)
    }
    const guest=new Uint8Array(128*1024),view=new DataView(guest.buffer)
    const get=p=>view.getUint32(p,true),put=(p,v)=>view.setUint32(p,v,true)
    let heap=4096
    const video=graphics({imports:new Map(),guest,view,get,put,gpu,handles:new Map([[1,{width:64,height:32}]]),
        alloc:n=>{heap+=n;return heap-n},release:()=>{}})
    function ok(ptr,slot,...args){
        const result=video.invoke(get(get(ptr)+4*slot),i=>[ptr,...args][i])
        if(result.n!==args.length+1||result.value!==0)throw Error('unexpected COM result '+slot)
    }
    const pp=256
    ;[64,32,22,1,0,0,1,1,1,1,75,2,0,0].forEach((v,i)=>put(pp+4*i,v))
    ok(video.create(32),16,0,1,1,80,pp,32)
    const d=get(32),entries=[]
    for(const slot of [26,27]){
        ok(d,slot,64,0,slot===26?0:101,1,36,0)
        const ptr=get(36)
        ok(ptr,11,0,64,40,0)
        const bytes=Uint8Array.from({length:64},(_,i)=>i+slot)
        guest.set(bytes,get(40))
        ok(ptr,12)
        entries.push([ptr,bytes])
    }
    ok(d,23,64,64,1,0,21,1,36,0)
    const tex=get(36)
    ok(tex,19,0,40,0,0)
    const addr=get(44)
    for(let i=0;i<4096;i++)put(addr+4*i,0xff123456)
    ok(tex,20,0)
    guest.fill(0,addr,addr+16384)
    entries.push([tex,null])
    const prior=new Map(resources)
    ok(d,5)
    for(const [ptr,expected] of entries){
        if(!prior.has(ptr)||resources.has(ptr))throw Error('managed eviction failed')
        ok(ptr,9)
        const copy=resources.get(ptr)
        if(!copy||copy===prior.get(ptr))throw Error('managed copy not replaced')
        ok(ptr,9)
        if(resources.get(ptr)!==copy)throw Error('duplicate replacement')
        // Submit staged uploads before reading from a separate command encoder.
        ok(d,17,0,0,0,0)
        await gpu.takePending()
        if(expected){
            const read=device.createBuffer({size:64,usage:GPUBufferUsage.MAP_READ|GPUBufferUsage.COPY_DST})
            try{
                const encoder=device.createCommandEncoder()
                encoder.copyBufferToBuffer(copy.gpuBuffer,0,read,0,64)
                device.queue.submit([encoder.finish()])
                await read.mapAsync(GPUMapMode.READ)
                const data=new Uint8Array(read.getMappedRange())
                if(data.some((v,i)=>v!==expected[i]))throw Error('buffer bytes differ')
                read.unmap()
            }finally{read.destroy()}
        }else{
            const data=await pixels(device,copy.gpuTexture)
            if(data.length!==16384||data.some((v,i)=>v!==[18,52,86,255][i%4]))throw Error('texture pixels differ')
        }
        ok(ptr,2)
        if(resources.has(ptr))throw Error('copy survived final release')
    }
    const report=await gpu.verify()
    if(report.errors.length)throw Error(report.errors.join(','))
    return {buffers:2,texels:4096,errors:report.errors}
}finally{
    device.createBuffer=create
    gpu.close()
}
