// XP guest settings only. Never change browser or host accessibility settings.
// Registry writes and WM_SETTINGCHANGE broadcasts are outside this virtual desktop.
export function coreSystemParameters(view,error){
    const state=new Map()
    const fail=n=>{error(n);return 0}
    const valid=(p,n)=>Number.isInteger(p)&&p>0&&p<=view.byteLength-n
    const read=p=>view.getUint32(p,true)
    const write=(p,n)=>view.setUint32(p,n,true)
    function invoke(action,size,p,flags){
        if(flags&~3)return fail(87)
        if(action===0x30){
            if(!valid(p,16))return fail(998)
            // Match BF2's fixed 1024x768 desktop profile.
            for(const [i,n] of [0,0,1024,768].entries())write(p+4*i,n)
            return 1
        }
        if(action===0x2001){
            state.set(0x2000,p>>>0)
            return 1
        }
        if(action===0x10||action===0x5e||action===0x2000){
            if(!valid(p,4))return fail(998)
            write(p,state.get(action)??0)
            return 1
        }
        // FILTERKEYS, TOGGLEKEYS and STICKYKEYS use consecutive GET/SET pairs.
        const key=action&~1
        if(![0x32,0x34,0x3a].includes(key))return fail(50)
        const bytes=key===0x32?24:8
        if(size!==bytes)return fail(87)
        if(!valid(p,bytes))return fail(998)
        if(read(p)!==bytes)return fail(87)
        if(action===key){
            const fields=state.get(key)
            for(let i=1;i<bytes/4;++i)write(p+4*i,fields?.[i-1]??(i===1?2:0))
        }else{
            const fields=[]
            for(let i=1;i<bytes/4;++i)fields.push(read(p+4*i))
            state.set(key,fields)
        }
        return 1
    }
    return {invoke,state}
}
