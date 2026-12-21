// The parent must service a task while the actual guest transport is waiting.
// No host WebSocket is opened, and no test relies on elapsed time.
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {Worker,isMainThread,parentPort,workerData} from 'node:worker_threads'

if(isMainThread){
    const bf=resolve(process.argv[2]),maple=resolve(process.argv[3])
    const src=(dir,file)=>readFileSync(resolve(dir,file),'utf8')
    assert.match(src(bf,'tools/browser.mjs'),/new Worker\('worker\.mjs',\{type:'module'\}\)/)
    assert.match(src(maple,'web/page.js'),/new Worker\('\/worker\.js'\)/)
    assert.match(src(maple,'web/worker.js'),/import\('\/network\.mjs'\)\).transport\(endpoints\)/)
    const bfWorker=src(bf,'web/worker.mjs')
    assert.match(bfWorker,/if\(typeof document!=='undefined'\)throw Error\('Guest runtime requires a dedicated Worker'\)\s+self.onmessage=/)
    for(const [dir,name] of [[bf,'tools/browser.mjs'],[maple,'web/page.js']]){
        assert.doesNotMatch(src(dir,name),/Atomics\.wait\s*\(|\.open\([^\n]*,\s*false\s*\)/)
    }
    const network=pathToFileURL(resolve(maple,'web/network.mjs')).href
    const {transport}=await import(network)
    const {archivePrefetch}=await import(pathToFileURL(resolve(bf,'web/archive_prefetch.mjs')))
    globalThis.document={}
    try{
        assert.throws(()=>transport([]),/dedicated Worker/)
        assert.throws(()=>archivePrefetch([],()=>{}),/dedicated Worker/)
    }finally{delete globalThis.document}
    const guest=new Worker(new URL(import.meta.url),{workerData:network})
    const requests=[]
    try{
        await new Promise((accept,reject)=>{
            guest.on('error',reject)
            guest.on('exit',code=>code?reject(Error('guest exit '+code)):accept())
            guest.on('message',({op,slot})=>{
                requests.push(op)
                // Complete the operation on the next event-loop turn.
                setImmediate(()=>{
                    const state=new Int32Array(slot,0,2)
                    if(op==='recv')new Uint8Array(slot,8,3).set([12,34,56])
                    Atomics.store(state,1,op==='recv'?3:0)
                    Atomics.store(state,0,1)
                    Atomics.notify(state,0)
                })
            })
        })
        assert.deepEqual(requests,['open','recv','close'])
    }finally{await guest.terminate()}
}else{
    globalThis.postMessage=()=>{}
    globalThis.Worker=class {
        constructor(url,options){
            assert.equal(url,'/socket-worker.mjs')
            assert.equal(options.type,'module')
        }
        postMessage(message){parentPort.postMessage(message)}
    }
    const {transport}=await import(workerData)
    const rpc=transport([{host:'fixture',port:7,route:'mock'}])
    const bytes=Uint8Array.of(0,0,0,0xcc)
    for(const op of ['open','recv','close']){
        assert.equal(rpc(op,3,'fixture',7,bytes),op==='recv'?3:0)
    }
    assert.deepEqual([...bytes],[12,34,56,0xcc])
}
