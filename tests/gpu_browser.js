const {presenter}=await import('./gpu.mjs')
const {checkTiles}=await import('./tiles.mjs')
const {CorePipelines}=await import('./cache.mjs')
const {CoreVariants}=await import('./variants.mjs')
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
        'override value:u32; @compute @workgroup_size(1) fn main(){outData[0]=value;}'+
        '@compute @workgroup_size(1) fn other(){outData[0]=value+2u;}'
    const build=(value,entryPoint='main',source=code)=>local.request('compute',[source,entryPoint,value],()=>{
        const module=local.resource('shader',source,()=>device.createShaderModule({code:source}))
        return device.createComputePipelineAsync({layout:'auto',compute:{module,entryPoint,constants:{value}}})
    })
    const a=await build(1),b=await build(2),c=await build(1,'other')
    const d=await build(1,'main',code.replace('=value;','=value+3u;'))
    if(new Set([a,b,c,d]).size!==4||await build(1)!==a||local.bucket('shader').size!==2)
        throw Error('compute specialization mismatch')
    const buffer=device.createBuffer({size:4,usage:GPUBufferUsage.STORAGE|GPUBufferUsage.COPY_SRC})
    const read=device.createBuffer({size:4,usage:GPUBufferUsage.MAP_READ|GPUBufferUsage.COPY_DST})
    try{
        const group=pipeline=>device.createBindGroup({layout:pipeline.getBindGroupLayout(0),
            entries:[{binding:0,resource:{buffer}}]})
        const first=group(a),second=group(b)
        for(const [pipeline,bindings,expected] of [[a,first,1],[b,first,null],[b,second,2],[c,group(c),3],[d,group(d),4],[a,first,1]]){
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
// Submit changed dynamic resources and pass state against the same pipeline.
// Restrict the red draw to a single pixel, then check the entire fresh target.
async function dynamicDraw(device,lookup){
    const original=lookup()
    for(const width of [2,4]){
        const offset=device.limits.minUniformBufferOffsetAlignment
        const uniform=device.createBuffer({size:offset+16,usage:GPUBufferUsage.UNIFORM})
        const read=device.createBuffer({size:width*4,usage:GPUBufferUsage.MAP_READ|GPUBufferUsage.COPY_DST})
        const texture=device.createTexture({size:[width,1],format:'rgba8unorm',
            usage:GPUTextureUsage.RENDER_ATTACHMENT|GPUTextureUsage.COPY_SRC})
        try{
            const bind=device.createBindGroup({layout:original.getBindGroupLayout(0),
                entries:[{binding:0,resource:{buffer:uniform,size:16}}]})
            const encoder=device.createCommandEncoder()
            const pass=encoder.beginRenderPass({colorAttachments:[{view:texture.createView(),
                loadOp:'clear',clearValue:[0,0,1,1],storeOp:'store'}]})
            const pipeline=lookup()
            if(pipeline!==original)throw Error('dynamic resource invalidated pipeline')
            pass.setPipeline(pipeline)
            pass.setViewport(0,0,width,1,0,1)
            pass.setScissorRect(width-1,0,1,1)
            pass.setBlendConstant([width/4,0,0,1])
            pass.setBindGroup(0,bind,[offset])
            pass.draw(3)
            pass.end()
            encoder.copyTextureToBuffer({texture},{buffer:read},[width,1])
            device.queue.submit([encoder.finish()])
            await read.mapAsync(GPUMapMode.READ)
            try{
                const pixels=new Uint8Array(read.getMappedRange())
                for(let i=0;i<width;i++){
                    const got=pixels.subarray(i*4,i*4+4).join(',')
                    if(got!==(i===width-1?'255,0,0,255':'0,0,255,255'))throw Error('dynamic pixel '+got)
                }
            }finally{read.unmap()}
        }finally{texture.destroy();read.destroy();uniform.destroy()}
    }
}

const view=await presenter(document.createElement('canvas'))
const cache=new CorePipelines()
const db=await caches.open('core-test-hints')
const hintURL=new URL('test-hints.json',location.href).href
const storage={scope:hintURL,write:raw=>db.put(hintURL,new Response(raw)),
    read:async()=>{const response=await db.match(hintURL);return response?.text()}}
try{
    for(let i=0;i<3;i++){
        if(i){
            const old=devices.at(-1)
            const shader=cache.resource('shader','held',()=>old.createShaderModule({code:
                '@compute @workgroup_size(1) fn main(){}'}))
            const pipeline=await old.createComputePipelineAsync({
                layout:'auto',compute:{module:shader,entryPoint:'main'}})
            let release
            const pending=cache.request('compute','held',()=>new Promise(resolve=>release=resolve))
            const stopped=pending.then(()=>false,error=>error.message==='retired pipeline')
            await Promise.resolve()
            old.destroy()
            await old.lost
            if(!await stopped || cache.size || cache.pending.size || cache.last || cache.device ||
               [...cache.resources.values()].some(bucket=>bucket.size))throw Error('stale device')
            let invoked=false
            const stale=()=>{invoked=true;return pipeline}
            const rejected=await cache.request('compute','after-loss',stale)
                .then(()=>false,error=>error.message==='retired pipeline')
            await cache.compile('after-loss-warm',stale,stale)
            if(!rejected||invoked||cache.size||cache.pending.size)throw Error('accepted detached request')
            release(pipeline)
            await new Promise(resolve=>setTimeout(resolve,0))
            if(cache.size || cache.pending.size)throw Error('late pipeline resurrected')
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
        // Carry only a ranked program/state ID through CacheStorage. On the
        // next device, see the same program and mask separately, then warm
        // the saved combination against the new modules. Finally corrupt it.
        const revision=JSON.stringify(['test',device.features.size,'rgba8unorm'])
        const hints=target.variantHints=new CoreVariants(cache,revision,storage,
            (...args)=>target.pipelineFor(...args,true))
        if(i===2)await storage.write('{broken')
        await hints.load()
        const first=pipeline(15)
        if(!i){
            pipeline(1)
            await hints.save()
        }else{
            pipeline(1,{...green,fragmentKey:'separate'})
            clearTimeout(hints.runTimer)
            await hints.run()
            const before=target.stats.pipelineCreations
            pipeline(1)
            if((target.stats.pipelinesWarmed||0)!==Number(i===1)||
               target.stats.pipelineCreations!==before+Number(i===2))throw Error('unexpected hint reuse '+i)
        }
        hints.dispose()
        target.variantHints=null
        const inputModule=device.createShaderModule({code:
            '@vertex fn d9_vs_main(@location(0) p:vec2f)->@builtin(position) vec4f {return vec4f(p,0,1);}'})
        const withInput=(stream,offset,stepMode)=>pipeline(15,{...program,pipelineVariants:undefined,
            vertexModule:inputModule,vertexBuffers:[{stream,arrayStride:16,stepMode,
                attributes:[{shaderLocation:0,format:'float32x2',offset}]}]})
        const vertex=withInput(0,0)
        if(vertex!==withInput(2,0,'vertex')||vertex===withInput(0,4)||vertex===withInput(0,0,'instance'))
            throw Error('D9WG vertex layout mismatch')
        await dynamicDraw(device,()=>pipeline(15))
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
await caches.delete('core-test-hints')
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
        return new Promise(()=>{})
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
                return new Promise(()=>{})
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
// Identical work after each replacement should require the same resources.
// Exercise both formats so an idle warmup cannot add a third render variant.
{
    const surface=document.createElement('canvas')
    const context=surface.getContext('webgpu')
    const originals=new Map(),counts=new Map()
    const configure=context.configure,unconfigure=context.unconfigure
    let owner,view,baseline
    try{
        context.configure=function(desc){
            if(owner||desc.device!==devices.at(-1))throw Error('overlapping canvas owners')
            owner=desc.device
            return configure.call(this,desc)
        }
        context.unconfigure=function(){
            if(!owner)throw Error('repeated canvas detach')
            owner=null
            return unconfigure.call(this)
        }
        for(const name of ['createBuffer','createTexture','createBindGroup','createShaderModule',
                           'createRenderPipelineAsync','createComputePipelineAsync']){
            const original=GPUDevice.prototype[name]
            originals.set(name,original)
            GPUDevice.prototype[name]=function(...args){
                if(this!==devices.at(-1))throw Error('stale allocation '+name)
                counts.set(name,(counts.get(name)||0)+1)
                return original.apply(this,args)
            }
        }
        for(let generation=0;generation<3;generation++){
            counts.clear()
            if(!view)view=await presenter(surface)
            for(const bpp of [16,32]){
                const pitch=bpp/4
                await view.draw({width:2,height:2,pitch,bpp,frame:new ArrayBuffer(pitch*2)},true)
            }
            if(owner!==devices.at(-1)||counts.size!==originals.size)throw Error('incomplete presenter generation')
            baseline??=new Map(counts)
            for(const [name,n] of counts)if(n!==baseline.get(name))throw Error('unstable '+name)
            if(generation<2){
                const current=owner
                current.destroy()
                await current.lost
            }
        }
        view.close()
        if(owner)throw Error('canvas still owned after close')
        await devices.at(-1).lost
    }finally{
        view?.close()
        for(const [name,original] of originals)GPUDevice.prototype[name]=original
        delete context.configure
        delete context.unconfigure
    }
}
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
        const pipeline=await createCompute.apply(this,args)
        started()
        await wait
        return pipeline
    }
    const operation=closing.compute({offset:0,an:0})
    await compiling
    closing.close()
    closing.close()
    try{
        // Neither the guest nor device destruction may depend on delivery
        // of the cancelled pipeline result.
        await operation.then(()=>{throw Error('close was ignored')},e=>{
            if(e.message!=='Presenter closed')throw e
        })
        await devices.at(-1).lost
    }finally{release()}
}finally{GPUDevice.prototype.createComputePipelineAsync=createCompute}
const {initialize}=await import('./bf/gpu.mjs')
const {pixels}=await import('./bf/replay.mjs')
const canvas=document.createElement('canvas')
const gpu=await initialize(canvas)
const ex=gpu.executor,host=ex.host
function checkDetached(host){
    for(const field of ['device','adapter','errors','readyPromise','context','limits','deviceFeatures']){
        if(host[field]!=null)throw Error('retained GPU host '+field)
    }
}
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
                checkDetached(host)
                if(ex.device||ex.adapter||ex.gpuErrors||ex.pipelineCache.device||ex.samplerCache.size||
                   ex.devices.size||ex.resources.size||ex.backBufferTexture||ex.variantHints||ex.pendingReadbacks.size)
                    throw Error('retained GPU state while waiting for replacement')
                if(answers.at(-1)!==i+'/2/16')throw Error('guest still waiting for replacement')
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
checkDetached(host)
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
// The browser may leave a queue fence unresolved on shutdown.
let entered
const waiting=new Promise(done=>entered=done)
try{
    GPUQueue.prototype.onSubmittedWorkDone=function(){
        entered()
        return new Promise(()=>{})
    }
    const verify=reopened.verify()
    await waiting
    // Keep a submitted snapshot waiting for mapAsync while its device closes.
    const captureTarget=replacement.createTexture({size:[3,1],format:'rgba8unorm',
        usage:GPUTextureUsage.COPY_SRC|GPUTextureUsage.RENDER_ATTACHMENT})
    let mappedBuffer,destroyed=0
    const destroy=GPUBuffer.prototype.destroy
    try{
        GPUBuffer.prototype.mapAsync=function(){
            mappedBuffer=this
            return new Promise(()=>{})
        }
        GPUBuffer.prototype.destroy=function(){
            if(this===mappedBuffer)destroyed++
            return destroy.call(this)
        }
        const snapshot=pixels(replacement,captureTarget)
        if(!mappedBuffer)throw Error('missing pending capture')
        verify.catch(()=>{})
        reopened.close()
        await snapshot.then(()=>{throw Error('snapshot survived loss')},e=>{
            if(!e.message.includes('capture device lost'))throw e
        })
        if(destroyed!==1)throw Error('capture buffer destroyed '+destroyed+' times')
    }finally{
        GPUBuffer.prototype.mapAsync=mapping
        GPUBuffer.prototype.destroy=destroy
    }
    await verify.then(()=>{throw Error('verification survived shutdown')},e=>{
        if(!e.message.includes('closed or lost'))throw e
    })
    if(reopened.executor.pipelineCache.deviceWaiters.size)throw Error('retained queue waiter')
}finally{
    GPUQueue.prototype.onSubmittedWorkDone=complete
    reopened.close()
}
await replacement.lost
// Use the actual BF2 stdcall device shim, keeping the same managed guest
// texture alive over two device replacements. Only the guest issues Reset.
const {graphics}=await import('./bf/d3d9.mjs')
const notices=[]
const resumed=await initialize(canvas,null,status=>notices.push([status.generation,status.lost]))
try{
    const guest=new Uint8Array(128*1024)
    const view=new DataView(guest.buffer),get=a=>view.getUint32(a,true),put=(a,n)=>view.setUint32(a,n,true)
    let heap=4096
    const video=graphics({imports:new Map(),alloc:size=>{heap+=size;return heap-size},
        release:()=>{},guest,view,get,put,gpu:resumed,handles:new Map([[1,{width:64,height:32}]])})
    const call=(ptr,index,...args)=>video.invoke(get(get(ptr)+4*index),i=>i?args[i-1]:ptr).value
    const ok=(...args)=>{const hr=call(...args);if(hr!==0)throw Error('D3D9 method '+args[1]+' hr '+hr)}
    const pp=256
    ;[64,32,22,1,0,0,1,1,1,1,75,2,0,0].forEach((v,i)=>put(pp+4*i,v))
    ok(video.create(32),16,0,1,1,80,pp,32)
    const device=get(32)
    ok(device,23,64,64,1,0,21,1,36,0)
    const texture=get(36)
    ok(texture,19,0,40,0,0)
    const addr=get(44)
    for(let j=0;j<4096;j++)put(addr+4*j,0xff123456)
    ok(texture,20,0)
    guest.fill(0,addr,addr+16384)
    let prior,baseline
    for(let i=0;i<3;i++){
        const executor=resumed.executor
        if(i){
            const old=executor.device
            executor.work=new Promise(()=>{})
            const drain=resumed.drain().then(()=>{throw Error('old drain survived device loss')},e=>{
                if(!e.message.includes('closed or lost'))throw e
            })
            await Promise.resolve()
            await Promise.resolve()
            if(!executor.readbackCancels.size)throw Error('missing pending checkpoint')
            old.destroy()
            await old.lost
            checkDetached(executor.host)
            await drain
            if(executor.pipelineCache.deviceWaiters.size||executor.readbackCancels.size)
                throw Error('retained drain waiter before recovery')
            if(call(device,3)!==0x88760868||call(device,16,pp)!==0x88760868)
                throw Error('lost device was usable')
            await executor.host.recover()
            if(executor.readbackCancels.size)throw Error('retained old checkpoint')
            if(call(device,3)!==0x88760869||call(device,17,0,0,0,0)!==0x88760868)
                throw Error('missing D3D9 reset notification')
            ok(device,16,pp)
        }
        ok(device,3)
        ok(device,41)
        ok(device,43,0,0,3,0xff123456,0x3f800000,0)
        ok(device,42)
        ok(device,17,0,0,0,0)
        await resumed.takePending()
        const live=executor.resources.get(texture)?.gpuTexture
        if(!live||live===prior)throw Error('missing fresh managed texture')
        prior=live
        const bytes=await pixels(executor.device,live)
        if(bytes.length!==16384||bytes.some((v,j)=>v!==[18,52,86,255][j%4]))
            throw Error('managed texture contents changed '+bytes.slice(0,4))
        for(let pass=0;pass<2;pass++){
            const report=await resumed.verify()
            if(report.errors.length)throw Error(report.errors.join(','))
            const cache=executor.pipelineCache
            const counts={handles:video.objects.size,surfaces:report.surfaces.length,
                devices:executor.devices.size,resources:executor.resources.size,
                pipelines:cache.size,pending:cache.pending.size,waiters:cache.deviceWaiters.size,
                modules:executor.moduleCache.size,samplers:executor.samplerCache.size,
                listeners:executor.host.deviceLostHandlers.size,readbacks:executor.pendingReadbacks.size}
            baseline??=counts
            for(const [name,n] of Object.entries(counts)){
                if(n!==baseline[name])throw Error('generation '+i+' '+name+' '+baseline[name]+' -> '+n)
            }
        }
    }
    if(JSON.stringify(notices)!=='[[0,true],[1,false],[1,true],[2,false]]')throw Error('unexpected device notifications')
}finally{resumed.close()}
checkDetached(resumed.executor.host)
if(resumed.executor.host.deviceLostHandlers.size||resumed.executor.resources.size||
   resumed.executor.devices.size||resumed.executor.pipelineCache.size)
    throw Error('managed device cleanup')
if(errors.length)throw Error(errors.join(','))
const {threaded}=await import('./bf/render_queue.mjs')
const WorkerImpl=globalThis.Worker
let renderer,thread
try{
    globalThis.Worker=class extends WorkerImpl{
        constructor(...args){super(...args);renderer=this}
    }
    thread=await threaded(new OffscreenCanvas(64,32),null,'data:application/wasm;base64,AGFzbQEAAAA=')
    for(let i=0;i<3;i++){
        if(i){
            const states=[]
            await new Promise((resolve,reject)=>{
                function notify({data}){
                    if(data.error)reject(Error(data.error))
                    if(!data.deviceState)return
                    states.push([thread.generation,thread.lost])
                    if(!thread.lost){
                        renderer.removeEventListener('message',notify)
                        resolve()
                    }
                }
                renderer.addEventListener('message',notify)
                renderer.postMessage({op:'test-loss'})
            })
            if(JSON.stringify(states)!==JSON.stringify([[i-1,true],[i,false]]))
                throw Error('render worker lost notification '+JSON.stringify(states))
        }
        const id={device_handle:1},size={width:64,height:32}
        thread.create({...id,...size,hwnd:1,backbuffer_format:22,windowed:1,behavior_flags:80})
        thread.command('BeginScene',id)
        thread.command('Clear',{...id,clear_flags:1,color:0xff123456+i,rect_count:0})
        thread.command('EndScene',id)
        thread.command('Present',{...id,...size,hwnd:1,x:0,y:0})
        await thread.takePending()
        await thread.drain()
        const data=await thread.pixels()
        if(data.length!==8192||data.some((v,j)=>v!==[18,52,86+i,255][j%4]))throw Error('worker pixel mismatch')
        const result=await thread.verify()
        if(result.errors.length)throw Error(result.errors.join(','))
    }
}finally{
    globalThis.Worker=WorkerImpl
    if(thread){thread.close();thread.close()}
    else renderer?.terminate()
}
try{
    thread.create({})
    throw Error('closed render worker accepted device')
}catch(e){if(e.message!=='D9WG executor closed')throw e}
return {generations,workerRecoveries:2,guestResets:2,rebuilt:ex.stats.deviceRecoveries,render:'RGB565/BGRA',compute:'tiles',pipeline:'D9WG'}
