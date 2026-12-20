// One guest process, one byte-oriented screen. Keep the entire console graph
// in the handle table so diagnostic checkpoints preserve shared output state.
export function coreConsole(guest,handles,next,error,block){
    const view=new DataView(guest.buffer,guest.byteOffset,guest.byteLength)
    const put=(p,n)=>view.setUint32(p,n,true)
    const span=(p,n)=>p>0&&n>=0&&p<=guest.length-n
    const fail=code=>{error(code);return 0}
    const attached=()=>handles.get('console')
    function attach(){
        if(attached())return fail(5)
        const state={width:80,height:25,rect:[0,0,79,24],x:0,y:0,title:'',
            cells:new Uint8Array(2000).fill(32),queue:[],mode:[7,3],std:[next(),next(),next()]}
        handles.set('console',state)
        state.std.forEach((id,i)=>handles.set(id,{kind:'console',state,output:+!!i}))
        return 1
    }
    function detach(){
        const state=attached()
        if(!state)return 1
        for(const id of state.std)handles.delete(id)
        handles.delete('console')
        return 1
    }
    function control(callback,add){
        const state=attached()
        if(!state)return fail(6)
        const handlers=state.handlers??=[]
        if(!callback)state.ignoreCtrlC=!!add
        else if(add)handlers.push(callback)
        else{
            const index=handlers.lastIndexOf(callback)
            if(index<0)return fail(87)
            handlers.splice(index,1)
        }
        return 1
    }
    function standard(which){
        const index=-10-(which|0)
        if(index<0||index>2){error(6);return 0xffffffff}
        return attached()?.std[index]??0
    }
    function title(p){
        const state=attached()
        if(!state)return fail(6)
        if(!span(p,1))return fail(998)
        const bytes=guest.subarray(p,p+65536),end=bytes.indexOf(0)
        if(end<0)return fail(87)
        state.title=new TextDecoder('windows-1252').decode(bytes.subarray(0,end))
        return 1
    }
    function mode(id,value,query){
        const h=handles.get(id)
        if(h?.kind!=='console')return fail(6)
        if(query){
            if(!span(value,4))return fail(998)
            put(value,h.state.mode[h.output])
        }else{
            if(value&~(h.output?3:0xff)||!h.output&&(value&4)&&!(value&2))return fail(87)
            h.state.mode[h.output]=value
        }
        return 1
    }
    function screen(api,id,b,c,d,out){
        const h=handles.get(id)
        if(h?.kind!=='console'||!h.output)return fail(6)
        const s=h.state,[l,t,r,bottom]=s.rect
        if(api==='SetConsoleWindowInfo'){
            if(!span(c,8))return fail(998)
            const rect=s.rect.map((v,i)=>view.getInt16(c+i*2,true)+(b?0:v))
            const [x,y,right,last]=rect
            if(x<0||y<0||right<x||last<y||right>=s.width||last>=s.height)return fail(87)
            s.rect=rect
            return 1
        }
        const pos=api==='WriteConsoleOutputCharacterA'?d:b
        const x=pos<<16>>16,y=pos>>16
        if(api==='SetConsoleScreenBufferSize'){
            if(x<=r-l||y<=bottom-t)return fail(87)
            if(x*y>4194304)return fail(8)
            const cells=new Uint8Array(x*y).fill(32)
            for(let i=0;i<Math.min(s.height,y);i++)
                cells.set(s.cells.subarray(i*s.width,i*s.width+Math.min(s.width,x)),i*x)
            s.width=x;s.height=y;s.cells=cells
            s.x=Math.min(x-1,s.x);s.y=Math.min(y-1,s.y)
            const dx=Math.min(0,x-1-r),dy=Math.min(0,y-1-bottom)
            s.rect=[l+dx,t+dy,r+dx,bottom+dy]
            return 1
        }
        if(x<0||x>=s.width||y<0||y>=s.height)return fail(87)
        if(api==='SetConsoleCursorPosition'){
            s.x=x;s.y=y
            const dx=x<l?x-l:Math.max(0,x-r),dy=y<t?y-t:Math.max(0,y-bottom)
            s.rect=[l+dx,t+dy,r+dx,bottom+dy]
            return 1
        }
        const start=y*s.width+x,n=Math.min(c,s.cells.length-start)
        if(!span(out,4)||n&&!span(b,n))return fail(998)
        s.cells.set(guest.subarray(b,b+n),start)
        put(out,n)
        return 1
    }
    function write(id,p,n,out,overlapped){
        const h=handles.get(id)
        if(!span(out,4))return fail(998)
        put(out,0)
        if(h?.kind!=='console'||!h.output)return fail(6)
        if(overlapped)return fail(50)
        if(n&&!span(p,n))return fail(998)
        const s=h.state,processed=s.mode[1]&1,wrap=s.mode[1]&2
        function line(){
            s.x=0
            if(++s.y===s.height){
                s.y--
                s.cells.copyWithin(0,s.width)
                s.cells.fill(32,s.width*s.y)
            }
        }
        function emit(ch){
            s.cells[s.y*s.width+s.x]=ch
            if(s.x+1<s.width)s.x++
            else if(wrap)line()
        }
        for(const ch of guest.subarray(p,p+n)){
            if(processed&&ch===13)s.x=0
            else if(processed&&ch===10)line()
            else if(processed&&ch===8)s.x=Math.max(0,s.x-1)
            else if(processed&&ch===9){
                for(let i=8-s.x%8;i>0;i--)emit(32)
            }else if(!processed||ch!==7)emit(ch)
        }
        screen('SetConsoleCursorPosition',id,s.x|(s.y<<16))
        put(out,n)
        return 1
    }
    function key(event,scan){
        const s=attached()
        if(!s||!scan||!event.keyCode||s.queue.length>=4096)return
        const down=event.type==='keydown'
        if(!down&&event.type!=='keyup')return
        const vk=event.keyCode,ch=event.key?.length===1?event.key.charCodeAt(0):[8,9,13,27].includes(vk)?vk:0
        const flags=(event.altKey?2:0)|(event.ctrlKey?8:0)|(event.shiftKey?16:0)|(scan&128?256:0)
        s.queue.push({down,vk,scan:scan&127,ch:ch<128?ch:63,flags})
    }
    function read(id,p,count,out){
        const h=handles.get(id)
        if(h?.kind!=='console'||h.output)return fail(6)
        if(!count)return fail(87)
        if(!span(p,count*20)||!span(out,4))return fail(998)
        function poll(){
            if(handles.get(id)!==h)return {value:0,lastError:6}
            const q=h.state.queue
            if(!q.length)return
            const batch=q.splice(0,count)
            let at=p
            for(const e of batch){
                put(at,1);put(at+4,+e.down);put(at+8,1|(e.vk<<16))
                put(at+12,e.scan|(e.ch<<16));put(at+16,e.flags)
                at+=20
            }
            put(out,batch.length)
            return 1
        }
        if(poll())return 1
        block(poll,0xffffffff,0,true)
        return 0
    }
    return {attach,detach,control,standard,title,mode,screen,write,key,read,codePage:()=>attached()?1252:fail(6)}
}
