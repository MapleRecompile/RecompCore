// Cache scope is one device. Program variants may retain keys, never authoritative values.
export class CorePipelines {
    constructor() {
        this.entries=new Map()
        this.pending=new Map()
        this.resources=new Map()
        this.deviceWaiters=new Set()
        this.epoch=0
        this.stats={hits:0,misses:0,coalesced:0,created:0,failed:0}
    }
    bind(device){
        if(this.device===device)return this
        for(const cancel of this.deviceWaiters)cancel()
        this.deviceWaiters.clear()
        this.clear()
        this.device=device
        const token=this.binding={}
        const retire=()=>{
            if(this.binding===token)this.bind(null)
        }
        device?.lost?.then(retire,retire)
        return this
    }
    // A pending map or queue fence may never settle after device loss.
    // Remove completed waiters immediately, even on a long-lived device.
    async waitForDevice(device,start){
        const token=this.binding
        const check=()=>{
            if(!device||device!==this.device||token!==this.binding)throw Error('GPU device closed or lost')
        }
        check()
        let cancel
        const retired=new Promise((_,reject)=>{
            cancel=()=>reject(Error('GPU device closed or lost'))
            this.deviceWaiters.add(cancel)
        })
        try{
            const value=await Promise.race([retired,Promise.resolve().then(()=>{check();return start()})])
            check()
            return value
        }finally{this.deviceWaiters.delete(cancel)}
    }
    bucket(kind){
        if(!this.resources.has(kind))this.resources.set(kind,new Map())
        return this.resources.get(kind)
    }
    resource(kind,key,create){
        if(this.device===null)throw Error("retired resource")
        const map=this.bucket(kind)
        if(!map.has(key)){
            const generation=this.epoch
            const value=create()
            if(generation!==this.epoch)throw Error('retired resource')
            map.set(key,value)
        }
        return map.get(key)
    }
    get size(){return this.entries.size}
    get(key){
        if(this.last && this.last.key===key){this.stats.hits++;return this.last.value}
        const value=this.entries.get(key)
        if(value!==undefined){this.stats.hits++;this.last={key,value}}
        else this.stats.misses++
        return value
    }
    cancel(key){
        const pending=this.pending.get(key)
        if(!pending)return
        this.pending.delete(key)
        pending.cancel()
    }
    set(key,value){
        if(this.device===null)throw Error("retired pipeline")
        this.cancel(key)
        this.entries.set(key,value)
        this.last={key,value}
        this.stats.created++
        return this
    }
    delete(key){
        this.cancel(key)
        if(this.last?.key===key)this.last=null
        return this.entries.delete(key)
    }
    clear(){
        this.epoch++
        this.last=null
        for(const map of this.resources.values())map.clear()
        this.entries.clear()
        for(const key of this.pending.keys())this.cancel(key)
    }
    request(kind,signature,create){
        const key=JSON.stringify([kind,signature])
        const cached=this.get(key)
        if(cached!==undefined)return Promise.resolve(cached)
        return this.compile(key,create)
    }
    // Optional warmups start immediately and may be superseded by a draw.
    compile(key,create,prepare=null){
        // A detached cache stays closed until the owner binds a replacement.
        // A never-bound cache remains usable for device-independent callers.
        if(this.device===null)return prepare?Promise.resolve():Promise.reject(Error("retired pipeline"))
        if(this.pending.has(key)){
            this.stats.coalesced++
            return this.pending.get(key).wait(!!prepare)
        }
        // Retire waiters even if the browser never settles its compile.
        // A late result must not clear a replacement with the same signature.
        const job={}
        let accept,fail
        job.promise=new Promise((resolve,reject)=>{accept=resolve;fail=reject})
        // One compile can serve both an optional warmup and a required
        // request. Only the optional waiter may ignore device retirement.
        job.wait=optional=>{
            if(!optional){
                job.required=true
                return job.promise
            }
            return job.optional??=job.promise.catch(error=>{
                if(!job.cancelled)throw error
            })
        }
        const result=job.wait(!!prepare)
        job.cancel=()=>{
            job.cancelled=true
            if(job.required)this.stats.failed++
            fail(Error('retired pipeline'))
        }
        const current=()=>this.pending.get(key)===job
        this.pending.set(key,job)
        const start=async()=>{
            try{
                if(!prepare)await Promise.resolve()
                if(!current())return
                const value=await create()
                if(!current())return
                if(prepare)prepare(value)
                if(!current())return
                this.pending.delete(key)
                this.set(key,value)
                accept(value)
            }catch(error){
                if(!current())return
                this.pending.delete(key)
                this.stats.failed++
                fail(error)
            }
        }
        start()
        return result
    }
}
