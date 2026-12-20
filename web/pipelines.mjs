// Cache scope is one device. Program variants may retain keys, never authoritative values.
export class CorePipelines {
    constructor() {
        this.entries=new Map()
        this.pending=new Map()
        this.resources=new Map()
        this.epoch=0
        this.stats={hits:0,misses:0,coalesced:0,created:0,failed:0}
    }
    bind(device){
        if(this.device===device)return this
        this.clear()
        this.device=device
        const token=this.binding={}
        device?.lost?.then(()=>{
            if(this.binding===token)this.bind(null)
        })
        return this
    }
    bucket(kind){
        if(!this.resources.has(kind))this.resources.set(kind,new Map())
        return this.resources.get(kind)
    }
    resource(kind,key,create){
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
        if(this.pending.has(key)){
            this.stats.coalesced++
            return this.pending.get(key).promise
        }
        // Retire waiters even if the browser never settles its compile.
        // A late result must not clear a replacement with the same signature.
        const job={}
        let accept,fail
        job.promise=new Promise((resolve,reject)=>{accept=resolve;fail=reject})
        job.cancel=()=>{
            if(prepare)return accept()
            this.stats.failed++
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
        return job.promise
    }
}
