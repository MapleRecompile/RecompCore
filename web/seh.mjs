// Cooperative i386 SEH. All callback frames and exception records reside in
// guest memory. Only one guest can run while a host continuation is active.
export function coreSeh({guest,r,get,put,teb,callback,continuations,terminate}){
    const cpp=0xe06d7363,end=0xffffffff
    let active,filtering=false
    function check(p,size){
        if(!Number.isInteger(p)||p<=0||p>guest.length-size)throw Error('invalid exception address')
        return p
    }
    function stack(p,size){
        if(p<get(teb+8)||p+size>get(teb+4)||p%4)throw Error('invalid exception stack')
        return check(p,size)
    }
    function invoke(pc,args,done,ebp,stdcall=false){
        stack(r[4]-4*(1+args.length),4*(1+args.length))
        callback(check(pc,1),args,done,!stdcall)
        if(ebp!==undefined)r[5]=ebp
    }
    // Process-wide, immediately after the CRT object slots, not in the
    // scheduler's per-thread TEB image.
    const filterSlot=teb+0x4844
    function exchange(pc){
        const previous=get(filterSlot)
        put(filterSlot,pc)
        return previous
    }
    function unhandled(ptr,done){
        const pc=get(filterSlot)
        if(!pc||filtering)return done(1)
        filtering=true
        invoke(pc,[ptr],result=>{
            filtering=false
            done(result===end||result===1?result:1)
        },undefined,true)
    }
    // Validate the entire path before calling the first finally funclet.
    function scopes(frame,stop){
        const table=get(frame+8),path=[]
        let level=get(frame+12)
        while(level!==stop && level!==end){
            if(level>=4096)throw Error('invalid SEH scope')
            const p=check(table,12)+12*level
            check(p,12)
            const parent=get(p)
            if(parent!==end&&parent>=level)throw Error('cyclic SEH scope')
            path.push({level,parent,filter:get(p+4),action:check(get(p+8),1)})
            level=parent
        }
        if(level!==stop)throw Error('unreachable SEH scope')
        return path
    }
    function local(frame,stop,ebp,done){
        stack(frame,16)
        const path=scopes(frame,stop)
        let i=0
        function step(){
            while(i<path.length){
                const entry=path[i++]
                put(frame+12,entry.parent)
                if(!entry.filter)return invoke(entry.action,[],step,ebp)
            }
            done(1)
        }
        step()
    }
    function cppFrame(record,frame,info,done){
        check(record,80);stack(frame,12);check(info,20)
        const magic=get(info)&0x1fffffff,count=get(info+4),map=get(info+8)
        let state=get(frame+8)|0
        if(magic<0x19930520||magic>0x19930522||count>4096||state< -1||state>=count)
            throw Error('invalid FuncInfo')
        if(!(get(record+4)&6)){
            if(get(record)===cpp && get(info+12))throw Error('unsupported C++ catch map')
            return done(1)
        }
        if(count)check(map,count*8)
        function step(){
            while(state>=0){
                const entry=map+8*state,next=get(entry)|0,action=get(entry+4)
                if(next< -1||next>=state)throw Error('invalid C++ unwind map')
                state=next
                put(frame+8,state)
                if(action)return invoke(action,[],step,frame+12)
            }
            done(1)
        }
        step()
    }
    function outer(record,frame,context,done){
        const flags=get(record+4)
        put(record+4,flags|2)
        function step(){
            const head=get(teb)
            if(head===frame){
                put(record+4,flags)
                return done()
            }
            stack(head,8)
            const next=get(head)
            if(next<=head||next>frame)throw Error('invalid SEH unwind chain')
            invoke(get(head+4),[record,head,context,0],disposition=>{
                if(disposition!==1)throw Error('unsupported SEH unwind disposition')
                put(teb,next)
                step()
            })
        }
        step()
    }
    function handler(record,frame,context,done){
        check(record,80);stack(frame-8,24)
        if(get(record+4)&6)return local(frame,end,frame+16,done)
        const path=scopes(frame,end),sp=r[4],ptr=stack(sp-8,8)
        put(ptr,record);put(ptr+4,context);put(frame-4,ptr)
        r[4]=ptr
        let i=0
        function finish(value){r[4]=sp;done(value)}
        function search(){
            while(i<path.length){
                const entry=path[i++]
                if(!entry.filter)continue
                return invoke(entry.filter,[],result=>{
                    if(!result)return search()
                    if((result|0)<0)return finish(0)
                    const target=stack(get(frame-8),4)
                    if(target>frame||target<sp)throw Error('invalid SEH landing stack')
                    if(active&&active.record!==record)throw Error('nested SEH transfer')
                    outer(record,frame,context,()=>local(frame,entry.level,frame+16,()=>{
                        put(frame+12,entry.parent)
                        if(active){
                            continuations.length=active.depth
                            active=undefined
                        }
                        r[4]=target;r[5]=frame+16;r[8]=entry.action
                    }))
                },frame+16)
            }
            finish(1)
        }
        search()
    }
    function raise(object,info){
        if(active||filtering||continuations.length)throw Error('unsupported nested C++ throw')
        check(object,1);check(info,16)
        const sp=r[4],record=stack(sp-804,804),context=record+80,ptr=context+716
        guest.fill(0,record,sp)
        ;[cpp,1,0,get(sp),3,0x19930520,object,info].forEach((v,i)=>put(record+4*i,v))
        put(ptr,record);put(ptr+4,context)
        put(context,0x10003)
        ;[r[7],r[6],r[3],r[2],r[1],r[0],r[5],get(sp)].forEach((v,i)=>put(context+156+4*i,v))
        put(context+196,sp+12)
        active={record,depth:continuations.length}
        r[4]=record
        function search(frame){
            if(frame===end)return unhandled(ptr,()=>{active=undefined;terminate(cpp)})
            stack(frame,8)
            if(frame<sp)throw Error('invalid exception registration')
            const next=get(frame)
            if(next<=frame)throw Error('cyclic exception registration')
            invoke(get(frame+4),[record,frame,context,0],result=>{
                if(result!==1)throw Error('cannot resume noncontinuable C++ exception')
                search(next)
            })
        }
        search(get(teb))
    }
    // Older checkpoints kept the filter in the current TEB.
    return {exchange,unhandled,handler,local,cppFrame,raise,
        snapshot:()=>get(filterSlot),
        restore:pc=>exchange(pc??get(teb+0x204))}
}
