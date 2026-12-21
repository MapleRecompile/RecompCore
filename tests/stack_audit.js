// Injected only after synthetic continuations and checkpoints are handled.
        const identity=bound.dll.toLowerCase()+'!'+(typeof bound.s==='number'?'#'+bound.s:bound.s)
        const expectation=expectedPops.get(identity)
        if(expectation===undefined)return originalHost(bound)
        const sp=r[4],ret=get(sp),thread=threads.id
        const finish=auditStart(bound.key,sp,expectedWords.get(identity)??0)
        const result=originalHost(bound)
        // Callbacks build a guest return chain and cannot be checked here.
        const counts=r[8]===ret?globalThis.checked:globalThis.deferred
        if(counts===globalThis.checked&&(r[4]!==sp+4+4*expectation||threads.id!==thread))
            throw Error('unexpected ABI at '+bound.key+' pop '+(r[4]-sp-4)+' expected '+4*expectation)
        if(counts===globalThis.deferred){
            if(!['_initterm','LoadLibraryA','LoadLibraryExA'].includes(bound.s))
                throw Error('unreviewed deferred import '+bound.key)
            const stack=callbacksByThread.get(thread)??[]
            callbacksByThread.set(thread,stack)
            stack.push({finish,key:bound.key,ret,sp:sp+4+4*expectation})
            if(bound.s==='_initterm'){
                // Only in the temporary audit copy. Replace the final RET in
                // the chain, then restore it before resuming the caller.
                if(get(sp)!==ret||r[4]>sp)throw Error('initializer return chain')
                put(sp,__CORE_RESUME_PC__)
            }
        }
        else finish()
        counts[bound.key]=(counts[bound.key]||0)+1
        return result
    }
    const callbacksByThread=new Map()
    function checkedResume(initializer){
        const saved=callbacksByThread.get(threads.id)?.pop()
        if(!saved||r[4]!==saved.sp||initializer!==saved.key.endsWith('!_initterm'))
            throw Error('deferred import stack mismatch')
        if(initializer){
            put(saved.sp-4,saved.ret)
            r[8]=saved.ret
        }
        if(r[8]!==saved.ret)throw Error('deferred return PC mismatch')
        saved.finish()
        globalThis.resumed[saved.key]=(globalThis.resumed[saved.key]||0)+1
    }
    const expectedWords=new Map(Object.entries(__CORE_WORD_TABLE__))
    const expectedPops=new Map(Object.entries(__CORE_POP_TABLE__))
    function originalHost(bound){
