const {presenter}=await import('./gpu.mjs')
const {checkTiles}=await import('./tiles.mjs')
const {CorePipelines}=await import('./cache.mjs')
await import('./bf/gpu/d9wg_pipeline_state.js')
// The harness schedules prewarming explicitly. Each mode owns a fresh device.
globalThis.requestIdleCallback=undefined
function disable(cache){
    cache.get=()=>undefined
    cache.set=()=>cache
    cache.request=async(kind,key,make)=>make()
    cache.resource=(kind,key,make)=>make()
}

function materials(device,cache){
    const target={device,pipelineCache:cache,stats:{pipelineHits:0,pipelineCreations:0},
        gpuErrors:{scoped:(_,make)=>({object:make(),checked:Promise.resolve()})},objectId:()=>1,
        ...D9WGPipelineState.createMethods({SHADER_STAGE_VERTEX:1,SHADER_STAGE_FRAGMENT:2,isBlendableGPUFormat:()=>true})}
    const vertexModule=device.createShaderModule({code:`
        @vertex fn d9_vs_main(@builtin(vertex_index) i:u32)->@builtin(position) vec4f {
            return vec4f(array(vec2f(-1,-1),vec2f(3,-1),vec2f(-1,3))[i],0,1);}`})
    const programs=['1,0,0','0,1,0','0,0,1'].map(rgb=>({
        vertexModule,vertexKey:'vs',fragmentKey:rgb,vertexBuffers:[],samplerIndices:[],
        fragmentModule:device.createShaderModule({code:
            '@fragment fn d9_ps_main()->@location(0) vec4f {return vec4f('+rgb+',1);}'})}))
    const pipeline=(index,warm=false)=>target.pipelineFor(programs[index],
        {stencilFront:{},stencilBack:{},extraWriteMasks:[],colorFormats:['rgba8unorm'],writeMask:15},
        'triangle-list',undefined,warm)
    const uniform=device.createBuffer({size:16,usage:GPUBufferUsage.UNIFORM})
    const read=device.createBuffer({size:32,usage:GPUBufferUsage.MAP_READ|GPUBufferUsage.COPY_DST})
    const texture=device.createTexture({size:[8,1],format:'rgba8unorm',
        usage:GPUTextureUsage.RENDER_ATTACHMENT|GPUTextureUsage.COPY_SRC})
    async function draw(index){
        const p=pipeline(index)
        const group=device.createBindGroup({layout:p.getBindGroupLayout(0),
            entries:[{binding:0,resource:{buffer:uniform}}]})
        const encoder=device.createCommandEncoder()
        const pass=encoder.beginRenderPass({colorAttachments:[{view:texture.createView(),
            loadOp:'clear',clearValue:[0,0,0,0],storeOp:'store'}]})
        pass.setPipeline(p)
        pass.setBindGroup(0,group,[0])
        pass.draw(3)
        pass.end()
        encoder.copyTextureToBuffer({texture},{buffer:read},[8,1])
        device.queue.submit([encoder.finish()])
        await read.mapAsync(GPUMapMode.READ)
        try{
            const actual=new Uint8Array(read.getMappedRange())
            if(!actual.every((v,i)=>v===(i%4===index||i%4===3?255:0)))throw Error('material '+index)
        }finally{read.unmap()}
    }
    return {draw,pipeline,close(){texture.destroy();read.destroy();uniform.destroy()}}
}

const result={},errors=[]
for(const mode of ['off','cold','hot','prewarm']){
    let maple,warm
    globalThis.inspectCache=(cache,run)=>{
        maple=cache
        warm=run
        if(mode==='off')disable(cache)
    }
    const view=await presenter(document.createElement('canvas'))
    const device=maple.device
    device.addEventListener('uncapturederror',e=>errors.push(e.error.message))
    device.pushErrorScope('validation')
    const bf=new CorePipelines().bind(device)
    if(mode==='off')disable(bf)
    const scene=materials(device,bf)
    async function frame(width,height,bpp){
        const pitch=width*bpp/8
        const frame=Uint8Array.from({length:pitch*height},(_,j)=>j*43+7).buffer
        // Presenter compares every channel with the CPU reference before unmapping.
        await view.draw({width,height,pitch,bpp,frame},true)
    }
    try{
        if(mode==='hot'){
            await frame(3,2,16)
            await frame(7,3,32)
            await scene.draw(0)
            await scene.draw(1)
        }else if(mode==='prewarm'){
            if((await warm()).length)throw Error('presenter warmup')
            await scene.pipeline(0,true)
            await scene.pipeline(1,true)
        }
        const primed=mode==='hot'||mode==='prewarm'
        if(maple.size!==(primed?3:mode==='off'?0:1)||bf.size!==(primed?2:0))throw Error('initial '+mode)
        for(let i=0;i<rounds;i++){
            if(i)await new Promise(resolve=>setTimeout(resolve,1000))
            for(const spec of [[3,2,16],[7,3,32],[17,4,16],[3,2,32]])await frame(...spec)
            await checkTiles(batch=>view.compute(batch))
            for(const id of [0,1,0,2])await scene.draw(id)
            for(const cache of [maple,bf]){
                if(cache.size!==(mode==='off'?0:3)||cache.pending.size||cache.stats.failed)
                    throw Error('cache '+mode+' '+i)
                if(primed&&!cache.stats.hits)throw Error('no reuse '+mode)
            }
        }
        const error=await device.popErrorScope()
        if(error||errors.length)throw Error(error?.message||errors.join())
        result[mode]={rounds,frames:4*rounds,materials:4*rounds,tiles:rounds}
    }finally{
        scene.close()
        bf.bind(null)
        view.close()
        if(maple.size||bf.size||maple.device||bf.device)throw Error('retirement')
    }
}
return result
