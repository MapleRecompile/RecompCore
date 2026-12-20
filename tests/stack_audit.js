// Injected only after synthetic continuations and checkpoints are handled.
        const expectation=expectedPops.get(bound.dll.toLowerCase()+'!'+
            (typeof bound.s==='number'?'#'+bound.s:bound.s))
        if(expectation===undefined)return originalHost(bound)
        const sp=r[4],ret=get(sp),thread=threads.id
        const result=originalHost(bound)
        // Callbacks build a guest return chain and cannot be checked here.
        const counts=r[8]===ret?globalThis.checked:globalThis.deferred
        if(counts===globalThis.checked&&(r[4]!==sp+4+4*expectation||threads.id!==thread))
            throw Error('unexpected ABI at '+bound.key+' pop '+(r[4]-sp-4)+' expected '+4*expectation)
        counts[bound.key]=(counts[bound.key]||0)+1
        return result
    }
    const expectedPops=new Map(Object.entries(__CORE_POP_TABLE__))
    function originalHost(bound){
