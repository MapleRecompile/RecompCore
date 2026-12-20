// A project supplies actual input, readiness, observation and disposal hooks.
export async function replay(scenario, launch, expected) {
    if (!/^[a-f0-9]{64}$/.test(expected) || !scenario.steps.length) throw Error('invalid scenario')
    const results=[]
    for(const mode of ['cold','warm']) {
        const controller=new AbortController()
        let session, rejectFault, timer, opening
        const failure=new Promise((_,reject)=>{rejectFault=reject})
        const fault=event=>rejectFault(Error(event.message||String(event)))
        const bounded=fn=>Promise.race([failure,Promise.resolve().then(fn)])
        try {
            timer=setTimeout(()=>fault('timeout'),scenario.timeoutMs??30000)
            opening=Promise.resolve().then(()=>launch(mode,controller.signal,fault))
            session=await Promise.race([failure,opening])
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
                results.push({mode,index,build:sha,scene:scenario.name,seed:scenario.seed??0,
                    passed:true,browser:typeof window!=='undefined'&&typeof document!=='undefined',elapsed:performance.now()-start,state})
            }
        } finally {
            clearTimeout(timer)
            controller.abort()
            if(session)await session.close()
            else opening?.then(late=>late?.close()).catch(()=>{})
        }
    }
    return results
}
