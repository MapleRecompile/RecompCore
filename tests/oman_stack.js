        // Installed only in the private browser replay. Keep ABI expectations
        // out of the recorder so the ledger can check observed deltas.
        const sample=stackSample(bound.key)
        const before=r[4],target=get(before),owner=threads.id
        const result=dispatchOriginal(bound)
        if(threads.id!==owner)throw Error('switched inside '+bound.key)
        if(r[8]===target)recordPop(sample.pops,before)
        else {
            const frames=pendingReturns.get(owner)??[]
            pendingReturns.set(owner,frames)
            const initializer=bound.s==='_initterm'
            frames.push({before,target,sample,initializer})
            sample.redirected++
            if(initializer){
                // The final RET in the initializer chain has no host callback.
                if(get(before)!==target||r[4]>before)throw Error('initializer chain')
                put(before,0xfff00f0)
            }
        }
        return result
    }
    const returnAudit={},pendingReturns=new Map()
    function stackSample(key){
        return returnAudit[key]??={pops:{},resumed:{},redirected:0,fast:0}
    }
    function recordPop(counts,before){
        const bytes=r[4]-before-4
        counts[bytes]=(counts[bytes]||0)+1
    }
    function resumeStack(initializer){
        const frames=pendingReturns.get(threads.id),saved=frames?.at(-1)
        if(initializer){
            if(!saved?.initializer)throw Error('unexpected initializer return')
            put(saved.before,saved.target)
            r[8]=saved.target
        }
        if(!saved||saved.initializer!==initializer||saved.target!==r[8])return
        recordPop(saved.sample.resumed,saved.before)
        frames.pop()
    }
    function dispatchOriginal(bound){
