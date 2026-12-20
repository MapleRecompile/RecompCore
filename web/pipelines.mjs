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
        if(!map.has(key))map.set(key,create())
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
    set(key,value){
        this.pending.delete(key)
        this.entries.set(key,value)
        this.last={key,value}
        this.stats.created++
        return this
    }
    delete(key){
        this.pending.delete(key)
        if(this.last?.key===key)this.last=null
        return this.entries.delete(key)
    }
    clear(){
        this.epoch++
        this.last=null
        for(const map of this.resources.values())map.clear()
        this.entries.clear()
        this.pending.clear()
    }
    request(kind,signature,create){
        const key=JSON.stringify([kind,signature])
        const cached=this.get(key)
        if(cached!==undefined)return Promise.resolve(cached)
        if(this.pending.has(key)){
            this.stats.coalesced++
            return this.pending.get(key)
        }
        const generation=this.epoch
        const current=()=>generation===this.epoch && this.pending.get(key)===task
        const task=Promise.resolve().then(()=>{
            if(!current()) throw Error('retired pipeline')
            return create()
        }).then(value=>{
            if(!current())throw Error('retired pipeline')
            this.set(key,value)
            return value
        }).catch(error=>{this.stats.failed++; throw error})
          .finally(()=>{if(current())this.pending.delete(key)})
        this.pending.set(key,task)
        return task
    }
}
