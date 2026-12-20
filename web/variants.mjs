// Persistent hints select pairs of programs and states already observed in this
// session. Never interpret strings from storage as shader code or descriptors.
export class CoreVariants {
    constructor(cache,version,storage,create){
        this.cache=cache
        this.epoch=cache.epoch
        this.version=version
        this.storage=storage
        this.create=create
        this.programs=new Map()
        this.states=new Map()
        this.counts=new Map()
        this.hints=[]
        this.left=16
    }
    dispose(){
        this.retired=true
        clearTimeout(this.saveTimer)
        clearTimeout(this.runTimer)
        this.programs.clear()
        this.states.clear()
        this.counts.clear()
        this.hints=[]
        this.left=0
    }
    async load(){
        try{
            const raw=await this.storage.read()
            if(this.retired||this.epoch!==this.cache.epoch||!raw || raw.length>65536)return
            const {version,rows}=JSON.parse(raw)
            if(version!==this.version || !Array.isArray(rows))return
            const seen=new Set()
            if(rows.length>128)return
            for(const row of rows){
                if(!Array.isArray(row)||row.length!==3)return
                const [id,key,n]=row
                if(typeof id!=='string'||!/^[0-9a-f]{1,8}$/.test(id)||typeof key!=='string'||!key||
                   !Number.isSafeInteger(n)||n<=0||seen.has(id+'|'+key))return
                seen.add(id+'|'+key)
            }
            this.hints=rows.sort((a,b)=>b[2]-a[2])
            this.schedule()
        }catch{} // A storage miss only affects prewarming.
    }
    observe(program,key,state,topology,strip){
        if(this.retired||this.cache.epoch!==this.epoch)return
        // The short ID ranks hints only. Pipeline lookup always uses the full key.
        if(!program.warmId){
            let h=2166136261
            for(let i=0;i<program.pipelineLayoutKey.length;i++)
                h=Math.imul(h^program.pipelineLayoutKey.charCodeAt(i),16777619)
            program.warmId=(h>>>0).toString(16)
        }
        const id=program.warmId
        let fresh=false
        if(!this.programs.has(id)&&this.programs.size<256){this.programs.set(id,program);fresh=true}
        if(!this.states.has(key)&&this.states.size<256){
            this.states.set(key,[structuredClone(state),topology,strip])
            fresh=true
        }
        const pair=id+'|'+key
        let row=this.counts.get(pair)
        if(!row&&this.counts.size<1024){row=[id,key,0];this.counts.set(pair,row)}
        if(row)row[2]++
        if(fresh)this.schedule()
        if(!this.saveTimer)this.saveTimer=setTimeout(()=>this.save(),5000)
    }
    async save(){
        clearTimeout(this.saveTimer)
        this.saveTimer=null
        if(this.retired||this.epoch!==this.cache.epoch)return
        const rows=[...this.counts.values()].sort((a,b)=>b[2]-a[2]).slice(0,128)
        const raw=JSON.stringify({version:this.version,rows})
        try{if(raw.length<=65536)await this.storage.write(raw)}catch{}
    }
    schedule(){
        if(!this.running&&this.hints.length&&this.left){
            this.running=true
            this.runTimer=setTimeout(()=>this.run(),0)
        }
    }
    async run(){
        const until=performance.now()+8
        while(this.left&&this.epoch===this.cache.epoch){
            const i=this.hints.findIndex(([id,key])=>this.programs.has(id)&&this.states.has(key))
            if(i<0)break
            const [[id,key]]=this.hints.splice(i,1)
            if(this.counts.has(id+'|'+key))continue
            this.left--
            try{await this.create(this.programs.get(id),...this.states.get(key))}catch{}
            if(this.left&&performance.now()>=until){
                this.runTimer=setTimeout(()=>this.run(),0)
                return
            }
        }
        this.running=false
    }
}
