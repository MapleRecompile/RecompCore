const {presenter}=await import('./gpu.mjs')
const {checkTiles}=await import('./tiles.mjs')
const {CorePipelines}=await import('./cache.mjs')
await import('./bf/gpu/d9wg_pipeline_state.js')
if(!navigator.gpu)throw Error('WebGPU unavailable')
const devices=[],errors=[]
const request=GPUAdapter.prototype.requestDevice
GPUAdapter.prototype.requestDevice=async function(...args){
    const device=await request.apply(this,args)
    device.addEventListener('uncapturederror',e=>errors.push(e.error.message))
    devices.push(device)
    return device
}
// Implicit bind group layouts are exclusive to their pipeline. Even an
// unchanged WGSL declaration must not resurrect a previous pipeline's group.
async function automaticLayouts(device){
    const local=new CorePipelines().bind(device)
    const code='@group(0) @binding(0) var<storage,read_write> outData:array<u32>;'+
        'override value:u32; @compute @workgroup_size(1) fn main(){outData[0]=value;}'
    const module=local.resource('shader',code,()=>device.createShaderModule({code}))
    const build=value=>local.request('compute',[code,'main',value],()=>
        device.createComputePipelineAsync({layout:'auto',compute:{module,entryPoint:'main',constants:{value}}}))
    const a=await build(1),b=await build(2)
    if(a===b||await build(1)!==a)throw Error('compute specialization mismatch')
    const buffer=device.createBuffer({size:4,usage:GPUBufferUsage.STORAGE|GPUBufferUsage.COPY_SRC})
    const read=device.createBuffer({size:4,usage:GPUBufferUsage.MAP_READ|GPUBufferUsage.COPY_DST})
    try{
        const group=pipeline=>device.createBindGroup({layout:pipeline.getBindGroupLayout(0),
            entries:[{binding:0,resource:{buffer}}]})
        const first=group(a),second=group(b)
        for(const [pipeline,bindings,expected] of [[a,first,1],[b,first,null],[b,second,2],[a,first,1]]){
            device.pushErrorScope('validation')
            const encoder=device.createCommandEncoder()
            const pass=encoder.beginComputePass()
            pass.setPipeline(pipeline)
            pass.setBindGroup(0,bindings)
            pass.dispatchWorkgroups(1)
            pass.end()
            encoder.copyBufferToBuffer(buffer,0,read,0,4)
            const command=encoder.finish()
            const error=await device.popErrorScope()
            if(expected===null){
                if(!error)throw Error('cross-pipeline automatic layout accepted')
                continue
            }
            if(error)throw Error(error.message)
            device.queue.submit([command])
            await read.mapAsync(GPUMapMode.READ)
            const result=new Uint32Array(read.getMappedRange())[0]
            read.unmap()
            if(result!==expected)throw Error('wrong compute specialization')
        }
    }finally{buffer.destroy();read.destroy();local.bind(null)}
}
const view=await presenter(document.createElement('canvas'))
const cache=new CorePipelines()
try{
    for(let i=0;i<3;i++){
        if(i){
            const old=devices.at(-1)
            old.destroy()
            await old.lost
            if(cache.size||cache.device)throw Error('stale device')
            for(const batch of [{offset:4,an:4},{offset:0,an:0}])try{
                await view.compute(batch)
                throw Error('accepted partial atlas')
            }catch(e){if(!e.message.includes('full atlas'))throw e}
        }
        if(devices.length!==i+1)throw Error('device rebuild count')
        const device=devices[i]
        device.pushErrorScope('validation')
        await automaticLayouts(device)
        for(const [width,bpp] of [[3,16],[3,32],[5,32],[3,16]]){
            const pitch=width*bpp/8
            const frame=Uint8Array.from({length:pitch*2},(_,j)=>j*43+7).buffer
            await view.draw({width,height:2,pitch,bpp,frame},true)
        }
        await checkTiles(batch=>view.compute(batch))
        const target={device,pipelineCache:cache.bind(device),stats:{pipelineHits:0,pipelineCreations:0},
            gpuErrors:{scoped:(_,make)=>({object:make(),checked:Promise.resolve()})},objectId:()=>1,
            ...D9WGPipelineState.createMethods({SHADER_STAGE_VERTEX:1,SHADER_STAGE_FRAGMENT:2,isBlendableGPUFormat:()=>true})}
        const module=device.createShaderModule({code:`
            @vertex fn d9_vs_main(@builtin(vertex_index) i:u32)->@builtin(position) vec4f {
                return vec4f(array(vec2f(-1,-1),vec2f(3,-1),vec2f(-1,3))[i],0,1);}
            @fragment fn d9_ps_main()->@location(0) vec4f {return vec4f(1,0,0,1);}`})
        const program={vertexKey:'vs',fragmentKey:'ps',vertexBuffers:[],samplerIndices:[],
            vertexModule:module,fragmentModule:module}
        const green={...program,fragmentModule:device.createShaderModule({code:
            '@fragment fn d9_ps_main()->@location(0) vec4f {return vec4f(0,1,0,1);}'})}
        const pipeline=(mask,shader=program)=>target.pipelineFor(shader,{stencilFront:{},stencilBack:{},extraWriteMasks:[],
            colorFormats:['rgba8unorm'],writeMask:mask},'triangle-list')
        const first=pipeline(15)
        if(first!==pipeline(15)||first===pipeline(1))throw Error('D9WG state mismatch')
        const uniform=device.createBuffer({size:16,usage:GPUBufferUsage.UNIFORM})
        const read=device.createBuffer({size:4,usage:GPUBufferUsage.MAP_READ|GPUBufferUsage.COPY_DST})
        const texture=device.createTexture({size:[1,1],format:'rgba8unorm',
            usage:GPUTextureUsage.RENDER_ATTACHMENT|GPUTextureUsage.COPY_SRC})
        try{
            const group=device.createBindGroup({layout:first.getBindGroupLayout(0),
                entries:[{binding:0,resource:{buffer:uniform}}]})
            for(const [mask,shader,expected] of [[15,program,'255,0,0,255'],[1,program,'255,0,255,255'],
                    [15,green,'0,255,0,255'],[15,program,'255,0,0,255']]){
                const encoder=device.createCommandEncoder()
                const pass=encoder.beginRenderPass({colorAttachments:[{view:texture.createView(),
                    loadOp:'clear',clearValue:[0,0,1,1],storeOp:'store'}]})
                pass.setPipeline(pipeline(mask,shader))
                pass.setBindGroup(0,group,[0])
                pass.draw(3)
                pass.end()
                encoder.copyTextureToBuffer({texture},{buffer:read},[1,1])
                device.queue.submit([encoder.finish()])
                await read.mapAsync(GPUMapMode.READ)
                const pixel=new Uint8Array(read.getMappedRange()).join(',')
                read.unmap()
                if(pixel!==expected)throw Error('D9WG pixel '+pixel)
            }
        }finally{texture.destroy();read.destroy();uniform.destroy()}
        const error=await device.popErrorScope()
        if(error)throw Error(error.message)
    }
}finally{view.close()}
await devices.at(-1).lost
if(errors.length||cache.size)throw Error('GPU validation: '+errors.join(','))
const generations=devices.length
const retained=await presenter(document.createElement('canvas'))
try{
    await checkTiles(async batch=>{
        if(!batch.an){
            // The guest has already recycled the delta, including its original bytes.
            new Uint8Array(batch.heap,batch.atlas,4).fill(0)
            const old=devices.at(-1)
            old.destroy()
            await old.lost
            await retained.compute({...batch,offset:8}).then(
                ()=>{throw Error('accepted atlas gap')},
                e=>{if(!e.message.includes('full atlas'))throw e})
        }
        await retained.compute(batch)
    })
}finally{retained.close()}
await devices.at(-1).lost
// Lose a live device after submission, first on a framebuffer update and
// then on a delta-only compute batch. Both requests must finish exactly once.
const interrupted=await presenter(document.createElement('canvas'))
const complete=GPUQueue.prototype.onSubmittedWorkDone
const mapping=GPUBuffer.prototype.mapAsync
try{
    const start=devices.length
    const frame=new ArrayBuffer(8)
    const data={width:2,height:2,pitch:4,bpp:16,frame}
    await interrupted.draw(data,true)
    new Uint16Array(frame)[3]=0xf800
    if(await interrupted.draw(data,true)!==1)throw Error('reused guest frame lost its last row')
    const lose=async()=>{
        const device=devices.at(-1)
        device.destroy()
        await device.lost
    }
    GPUQueue.prototype.onSubmittedWorkDone=async function(...args){
        GPUQueue.prototype.onSubmittedWorkDone=complete
        await complete.apply(this,args)
        await lose()
    }
    const draws=await Promise.all([interrupted.draw(data,true),interrupted.draw(data,true)])
    if(devices.length!==start+1||draws.join(',')!=='1,0')throw Error('in-flight frame recovery')
    await checkTiles(async batch=>{
        if(!batch.an){
            new Uint8Array(batch.heap,batch.atlas,4).fill(0)
            GPUBuffer.prototype.mapAsync=async function(...args){
                GPUBuffer.prototype.mapAsync=mapping
                await mapping.apply(this,args)
                await lose()
            }
        }
        await interrupted.compute(batch)
    })
    if(devices.length!==start+2)throw Error('in-flight tile recovery')
    await interrupted.draw({...data,width:0,pitch:0,frame:new ArrayBuffer(0)}).then(
        ()=>{throw Error('accepted invalid dimensions')},
        e=>{if(!e.message.includes('Invalid framebuffer'))throw e})
    let attempts=0
    GPUQueue.prototype.onSubmittedWorkDone=async function(...args){
        if(++attempts>2)throw Error('unbounded render retry')
        await complete.apply(this,args)
        await lose()
    }
    try{
        await interrupted.draw(data)
        throw Error('persistent loss accepted')
    }catch(e){if(!e.message.includes('closed or lost')||attempts!==2)throw e}
    GPUQueue.prototype.onSubmittedWorkDone=complete
    if(await interrupted.draw(data,true)!==1)throw Error('recovery after failed retry')
}finally{
    GPUQueue.prototype.onSubmittedWorkDone=complete
    GPUBuffer.prototype.mapAsync=mapping
    interrupted.close()
}
await devices.at(-1).lost
// Force a failed initialization and close a presenter while its replacement
// is still compiling. Neither device may become the next canvas owner.
const createCompute=GPUDevice.prototype.createComputePipelineAsync
try{
    GPUDevice.prototype.createComputePipelineAsync=async()=>{throw Error('injected compute failure')}
    const surface=document.createElement('canvas')
    try{
        await presenter(surface)
        throw Error('expected compute failure')
    }catch(e){if(e.message!=='injected compute failure')throw e}
    await devices.at(-1).lost
    GPUDevice.prototype.createComputePipelineAsync=createCompute
    const closing=await presenter(surface)
    const old=devices.at(-1)
    old.destroy()
    await old.lost
    let release,started
    const wait=new Promise(resolve=>{release=resolve})
    const compiling=new Promise(resolve=>{started=resolve})
    GPUDevice.prototype.createComputePipelineAsync=async function(...args){
        started()
        await wait
        return createCompute.apply(this,args)
    }
    const operation=closing.compute({offset:0,an:0})
    await compiling
    closing.close()
    closing.close()
    release()
    try{
        await operation
        throw Error('close was ignored')
    }catch(e){if(e.message!=='Presenter closed')throw e}
    await devices.at(-1).lost
}finally{GPUDevice.prototype.createComputePipelineAsync=createCompute}
const {initialize}=await import('./bf/gpu.mjs')
const {pixels}=await import('./bf/replay.mjs')
const canvas=document.createElement('canvas')
const gpu=await initialize(canvas)
const ex=gpu.executor,host=ex.host
const answers=[]
function surfaceRead(request){
    const {C,F}=globalThis.D9WGProtocol
    const view=new DataView(new ArrayBuffer(128))
    const fields={device_handle:1,width:64,height:32,format:22,row_count:1,
        destination_pitch:256,destination_bytes:256,
        response_offset:C.D9WG_QUERY_REGION_BYTES,request_id:request}
    for(const [name,value] of Object.entries(fields))view.setUint32(F.ReadbackSurface[name],value,true)
    return ex.onReadbackSurface(null,view,0,128,{writeGuestMemory(_,data){
        const result=new DataView(data.buffer,data.byteOffset,data.byteLength)
        answers.push([result.getUint32(0,true),result.getUint32(12,true),data.byteLength].join('/'))
    }})
}
try{
    for(let i=0;i<3;i++){
        if(i){
            const previous=host.device
            ex.pipelineCache.set('old',previous)
            ex.samplerCache.set('old',previous.createSampler())
            // Delay delivery of a completed map until its device has been
            // replaced. Teardown must unblock the guest with a single failure.
            let deliver,started
            const mapped=new Promise(resolve=>started=resolve)
            const gate=new Promise(resolve=>deliver=resolve)
            GPUBuffer.prototype.mapAsync=async function(...args){
                GPUBuffer.prototype.mapAsync=mapping
                await mapping.apply(this,args)
                started()
                await gate
            }
            const read=surfaceRead(i)
            try{
                await Promise.race([mapped,read.then(()=>{throw Error('readback did not map')})])
                previous.destroy()
                await previous.lost
                await Promise.all([host.recover(),host.recover()])
                if(answers.at(-1)!==i+'/2/16')throw Error('missing cancellation '+answers)
                await read
            }finally{
                GPUBuffer.prototype.mapAsync=mapping
                deliver()
            }
            if(host.device===previous||ex.device!==host.device||ex.pipelineCache.device!==host.device||
               ex.pipelineCache.size||ex.samplerCache.size||ex.devices.size||ex.backBufferTexture||
               ex.stats.deviceRecoveries!==i||host.generation!==i||host.deviceLostHandlers.size!==1)
                throw Error('D9WG recovery '+i)
        }
        const size={width:64,height:32},id={device_handle:1}
        gpu.create({...id,...size,hwnd:1,backbuffer_format:22,windowed:1,
            enable_auto_depth_stencil:1,auto_depth_stencil_format:75,behavior_flags:80})
        gpu.command('BeginScene',id)
        gpu.command('Clear',{...id,clear_flags:3,color:0xff123456+i,depth:1,stencil:0,rect_count:0})
        gpu.command('EndScene',id)
        gpu.command('Present',{...id,...size,hwnd:1,x:0,y:0})
        await gpu.takePending()
        const data=await pixels(ex.device,ex.backBufferTexture)
        if(data.length!==64*32*4||data.some((x,j)=>x!==[18,52,86+i,255][j%4]))throw Error('D9WG clear '+data.slice(0,4))
        const n=100+i
        await surfaceRead(n)
        if(answers.at(-1)!==n+'/1/272'||answers.length!==i*2+1)throw Error('surface responses '+answers)
        const report=await gpu.verify()
        if(report.errors.length)throw Error(report.errors.join(','))
    }
}finally{
    const last=host.device
    gpu.close()
    gpu.close()
    await last.lost
}
if(errors.length||host.device||host.deviceLostHandlers.size||ex.pipelineCache.size||ex.pipelineCache.device||
   ex.device||ex.backBufferTexture||ex.devices.size||ex.resources.size||ex.variantHints)
    throw Error('final device cleanup '+errors.join(','))
const reopened=await initialize(canvas)
try{
    gpu.create({width:42,height:42})
    throw Error('closed presenter accepted commands')
}catch(e){if(e.message!=='D9WG executor closed')throw e}
if(canvas.width!==64)throw Error('retired presenter resized canvas')
const replacement=reopened.executor.device
reopened.close()
await replacement.lost
return {generations,rebuilt:ex.stats.deviceRecoveries,render:'RGB565/BGRA',compute:'tiles',pipeline:'D9WG'}
