// Run in an isolated Node process. No pixels or timing are inferred from mocks.
import assert from 'node:assert/strict'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
const [bf,maple]=process.argv.slice(2).map(p=>resolve(p))
const load=p=>import(pathToFileURL(p))
const {default:{D3D9WebGPUExecutor}}=await load(bf+'/web/gpu/d3d9_executor.js')
const {presenter}=await load(maple+'/web/gpu.mjs')
let lose, render=0, compute=0, submitted=0
const noop=()=>{}, pipeline={getBindGroupLayout:noop}
function requestDevice(){
    return {
        lost:new Promise(resolve=>{lose=resolve}),
        createShaderModule:noop,createBuffer:noop,createBindGroup:noop,destroy:noop,
        createTexture:()=>({createView:noop,destroy:noop}),
        createCommandEncoder:()=>({
            beginRenderPass:()=>({setPipeline:noop,setBindGroup:noop,setScissorRect:noop,draw:noop,end:noop}),
            copyTextureToTexture:noop,finish:noop
        }),
        createComputePipelineAsync(){compute++;return pipeline},
        createRenderPipelineAsync(){render++;return pipeline},
        queue:{writeTexture:noop,submit(){submitted++},onSubmittedWorkDone:noop}
    }
}
Object.defineProperty(globalThis,'navigator',{value:{gpu:{
    requestAdapter:()=>({requestDevice}),getPreferredCanvasFormat:()=>'bgra8unorm'
}},configurable:true})
globalThis.GPUBufferUsage=globalThis.GPUTextureUsage={}
const canvas={getContext:()=>({configure:noop,unconfigure:noop,getCurrentTexture:noop})}
const cache=new D3D9WebGPUExecutor(canvas,{}).pipelineCache
const view=await presenter(canvas)
for(let generation=1;generation<=10;generation++){
    cache.bind({})
    assert.equal(cache.size,0)
    for(let i=0;i<1000;i++){
        const bpp=i%2?16:32,width=1+i%3,pitch=width*bpp/8
        if(!cache.get(bpp))cache.set(bpp,{generation})
        assert.equal(cache.get(bpp).generation,generation)
        await view.draw({width,height:1,pitch,bpp,frame:new ArrayBuffer(pitch)})
    }
    assert.equal(cache.size,2)
    assert.equal(render,2*generation)
    assert.equal(compute,generation)
    lose()
    await Promise.resolve()
    if(generation<10)await assert.rejects(view.compute({offset:4}),/full atlas/)
}
assert.equal(submitted,10000)
view.close()
console.log({submitted,compute,render})
