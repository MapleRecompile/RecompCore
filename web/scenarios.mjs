// A project supplies actual input, readiness, observation and disposal hooks.
export async function replay(scenario, launch, expected) {
    if (!/^[a-f0-9]{64}$/.test(expected) || !scenario.steps.length) throw Error('invalid scenario')
    const timeout=scenario.timeoutMs??30000
    const closeTimeout=scenario.closeTimeoutMs??Math.min(timeout,5000)
    for(const ms of [timeout,closeTimeout]){
        if(!Number.isFinite(ms)||ms<=0||ms>0x7fffffff)throw Error('invalid scenario timeout')
    }
    const results=[]
    for(const mode of ['cold','warm']) {
        const controller=new AbortController()
        let session, rejectFault, timer, opening, primary
        const failure=new Promise((_,reject)=>{rejectFault=reject})
        const fault=event=>rejectFault(Error(event?.message||String(event)))
        const bounded=fn=>Promise.race([failure,Promise.resolve().then(fn)])
        try {
            timer=setTimeout(()=>fault('timeout'),timeout)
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
        } catch(error) {
            primary=error
            throw error
        } finally {
            clearTimeout(timer)
            controller.abort()
            if(session){
                // A dead Worker may never acknowledge shutdown. Don't start
                // the warm run until teardown succeeds, or mask the first fault.
                let deadline
                try{
                    await Promise.race([Promise.resolve().then(()=>session.close()),
                        new Promise((_,reject)=>{
                            deadline=setTimeout(()=>reject(Error(mode+' close timeout')),closeTimeout)
                        })])
                }catch(error){
                    if(primary!==undefined)throw new AggregateError([primary,error],
                        String(primary)+' (cleanup: '+String(error)+')',{cause:primary})
                    throw error
                }finally{clearTimeout(deadline)}
            }else opening?.then(late=>late?.close()).catch(()=>{})
        }
    }
    return results
}
