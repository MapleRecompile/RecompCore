// Persist only allowlisted logical IDs. A project reconstructs the descriptor.
export class CoreWarmup {
    constructor(storage,namespace,version,allowed) {
        this.storage=storage
        this.key='RecompCore:'+namespace
        this.version=version
        this.allowed=new Set(allowed)
        this.counts=new Map()
        try {
            const raw=storage.getItem(this.key)
            if(!raw || raw.length>65536)return
            const data=JSON.parse(raw)
            if(data.version!==version || !Array.isArray(data.rows))return
            if(data.rows.length>128)return
            const restored=new Map()
            for(const row of data.rows) {
                if(!Array.isArray(row)||row.length!==2)return
                const [key,n]=row
                if(!this.allowed.has(key)||restored.has(key)||!Number.isSafeInteger(n)||n<=0||n>1e9)return
                restored.set(key,n)
            }
            this.counts=restored
        } catch {this.counts.clear()}
    }
    record(id){
        if(!this.allowed.has(id))return
        this.counts.set(id,Math.min(1e9,(this.counts.get(id)||0)+1))
    }
    save(){
        try {
            const rows=[...this.counts].sort((a,b)=>b[1]-a[1]).slice(0,128)
            this.storage.setItem(this.key,JSON.stringify({version:this.version,rows}))
        } catch { /* unavailable storage only disables the next warm start */ }
    }
    async run(create,{limit=8,budgetMs=30,concurrency=2,signal}={}){
        const ids=[...this.counts].sort((a,b)=>b[1]-a[1]).slice(0,Math.max(0,limit))
        const deadline=performance.now()+budgetMs
        const failures=[]
        const worker=async()=>{
            while(ids.length && !signal?.aborted && performance.now()<deadline){
                const [id]=ids.shift()
                try {await create(id)} catch {failures.push(id)}
            }
        }
        await Promise.all(Array.from({length:Math.min(concurrency,ids.length)},worker))
        return failures
    }
}
