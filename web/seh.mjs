// Cooperative i386 SEH. All callback frames and exception records reside in
// guest memory. Only one guest can run while a host continuation is active.
export function coreSeh({guest,r,get,put,teb,callback,continuations,terminate,isCppHandler,onCppCleanup}){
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
    function typeName(type){
        check(type,9)
        let name=''
        for(let p=type+8;p<type+520;p++){
            const byte=guest[check(p,1)]
            if(!byte)return name
            name+=String.fromCharCode(byte)
        }
        throw Error('unterminated C++ type name')
    }
    function matchType(ti,h){
        const type=get(h+4),name=type&&typeName(type)
        if(!name)return end
        const flags=get(h),array=check(get(ti+12),4),n=get(array)
        if(!n||n>4096)throw Error('invalid C++ type count')
        check(array,4+n*4)
        for(let i=1;i<=n;i++){
            const ct=check(get(array+4*i),28)
            if((get(ct)&2)&&!(flags&8))continue
            if((flags&8)&&(get(ti)&3&~flags))continue
            if(typeName(get(ct+4))===name)return ct
        }
        return 0
    }
    function findCatch(info,state,count,ti){
        const n=get(info+12),table=get(info+16)
        if(n>4096||!table)throw Error('invalid C++ catch map')
        check(table,n*20)
        let best
        for(let i=0;i<n;i++){
            const entry=table+20*i,low=get(entry),high=get(entry+4)
            if(low>high||high>=count)throw Error('invalid C++ try range')
            if(state<low||state>high||(best&&best.span<=high-low))continue
            const size=get(entry+12),handlers=get(entry+16)
            if(!size||size>4096)throw Error('invalid C++ handler count')
            check(handlers,size*16)
            for(let j=0;j<size;j++){
                const h=handlers+16*j,ct=matchType(ti,h)
                if(!ct)continue
                best={low,span:high-low,h,ct,pc:check(get(h+12),1)}
                break
            }
        }
        return best
    }
    function adjust(object,ct){
        const vb=get(ct+12)|0
        if(vb>=0){
            const base=check(object+vb,4),table=check(get(base),4)
            object=base+(get(check(table+(get(ct+16)|0),4))|0)
        }
        return check(object+(get(ct+8)|0),1)
    }
    function buildCatch({h,ct},object,frame,target,done){
        const offset=get(h+8)|0
        if(ct===end||!offset)return done()
        const props=get(ct),size=get(ct+20),ref=get(h)&8
        if(!size||size>0x1000000)throw Error('invalid C++ object size')
        const dest=frame+12+offset,bytes=ref?4:size
        if(dest<target||dest+bytes>frame-4)throw Error('invalid C++ catch slot')
        const source=check(props&1?object:adjust(object,ct),size)
        if(ref)put(dest,source)
        else if(props&1){
            if(size===4&&(get(ct+8)||(get(ct+12)|0)>=0)&&get(source))put(dest,adjust(get(source),ct))
            else guest.copyWithin(dest,source,source+size)
        }else if(get(ct+24)){
            invoke(get(ct+24),props&4?[source,1]:[source],done,frame+12,true)
            r[1]=dest
            return
        }else guest.copyWithin(dest,source,source+size)
        done()
    }
    function cppFrame(record,frame,info,done){
        check(record,80);stack(frame,12);check(info,20)
        const magic=get(info)&0x1fffffff,count=get(info+4),map=get(info+8)
        let state=get(frame+8)|0
        if(magic<0x19930520||magic>0x19930522||count>4096||state< -1||state>=count)
            throw Error('invalid FuncInfo')
        const unwinding=get(record+4)&6
        let hit,object,target,dtor
        if(!unwinding){
            if(get(record)!==cpp||!get(info+12)||state<0)return done(1)
            const ti=check(get(record+28),16)
            hit=findCatch(info,state,count,ti)
            if(!hit)return done(1)
            if(active?.record!==record)throw Error('unsupported foreign C++ transfer')
            object=check(get(record+24),1)
            dtor=get(ti+4)
            if(dtor)check(dtor,1)
            target=stack(get(stack(frame-4,4)),4)
            if(target>frame-4||target<record+804)throw Error('invalid C++ landing stack')
        }
        const stop=hit?.low??-1,path=[]
        if(count)check(map,count*8)
        while(state>stop){
            const entry=map+8*state,next=get(entry)|0,action=get(entry+4)
            if(next<stop||next>=state)throw Error('invalid C++ unwind map')
            if(action)check(action,1)
            path.push({next,action})
            state=next
        }
        let i=0
        function step(){
            while(i<path.length){
                const {next,action}=path[i++]
                put(frame+8,next)
                if(action){
                    invoke(action,[],()=>{
                        onCppCleanup?.(false)
                        step()
                    },frame+12)
                    onCppCleanup?.(true)
                    return
                }
            }
            if(!hit)return done(1)
            invoke(hit.pc,[],pc=>{
                check(pc,1)
                function land(){
                    continuations.length=active.depth
                    active=undefined
                    r[4]=target;r[5]=frame+12;r[8]=r[0]=pc
                }
                if(!dtor)return land()
                invoke(dtor,[],land)
                r[1]=object
            },frame+12)
        }
        if(unwinding)return step()
        buildCatch(hit,object,frame,target,()=>outer(record,frame,record+80,step))
    }
    // Some registered VC71 handlers are not standalone translated blocks.
    // Recognize only mov eax,FuncInfo / jmp rel32 / jmp [bound CRT IAT].
    function registration(pc,args,done){
        if(isCppHandler&&pc>0&&pc<=guest.length-10&&guest[pc]===0xb8&&guest[pc+5]===0xe9){
            const thunk=pc+10+(get(pc+6)|0)
            if(thunk>0&&thunk<=guest.length-6&&guest[thunk]===0xff&&guest[thunk+1]===0x25){
                const slot=get(thunk+2)
                if(slot&&slot<=guest.length-4){
                    const handler=get(slot)
                    if(isCppHandler(handler,slot)){
                        const info=check(get(pc+1),20)
                        invoke(handler,args,done)
                        r[0]=info
                        return
                    }
                }
            }
        }
        invoke(pc,args,done)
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
            registration(get(head+4),[record,head,context,0],disposition=>{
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
            registration(get(frame+4),[record,frame,context,0],result=>{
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
