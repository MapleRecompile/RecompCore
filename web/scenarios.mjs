// A project supplies actual input, readiness, observation and disposal hooks.
export async function replay(scenario, launch, expected) {
    if (!/^[a-f0-9]{64}$/.test(expected) || !scenario.steps.length) throw Error('invalid scenario')
    const results=[]
    for(const mode of ['cold','warm']) {
        const controller=new AbortController()
        let session, rejectFault, timer
        const failure=new Promise((_,reject)=>{rejectFault=reject})
        const fault=event=>rejectFault(Error(event.message||String(event)))
        const bounded=fn=>Promise.race([failure,Promise.resolve().then(fn)])
        try {
            timer=setTimeout(()=>fault('timeout'),scenario.timeoutMs??30000)
            session=await bounded(()=>launch(mode,controller.signal,fault))
            const digest=await bounded(()=>crypto.subtle.digest('SHA-256',session.loadedBytes))
            const sha=Array.from(new Uint8Array(digest),x=>x.toString(16).padStart(2,'0')).join('')
            if(sha!==expected) throw Error('unexpected loaded Wasm')
            await bounded(()=>session.ready())
            for(const [index,step] of scenario.steps.entries()) {
                const start=performance.now()
                if(step.input) await bounded(()=>session.input(step.input))
                if(step.until) await bounded(()=>session.waitFor(step.until))
                const state=await bounded(()=>session.observe())
                if(!await bounded(()=>step.check(state))) throw Error('assertion failed at step '+index)
                results.push({mode,index,elapsed:performance.now()-start,state})
            }
        } finally {
            clearTimeout(timer)
            controller.abort()
            await session?.close()
        }
    }
    return results
}
