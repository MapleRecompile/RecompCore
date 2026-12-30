// Cooperative WinMM function callbacks. The scheduler pumps an unwrapped
// monotonic clock between guest turns. No timer can re-enter a running CPU.
export function coreMultimediaTimers({view,span,now,accept,dispatch}){
    const min=1,max=65535,noCanDo=97,structError=129
    const timers=new Map(),periods=new Map()
    let serial=0,running=false
    const valid=ms=>Number.isInteger(ms)&&ms>=min&&ms<=max
    function timeGetDevCaps(ptr,length){
        if(length!==8||!span(ptr,8))return structError
        view.setUint32(ptr,min,true)
        view.setUint32(ptr+4,max,true)
        return 0
    }
    function timeBeginPeriod(ms){
        if(!valid(ms))return noCanDo
        periods.set(ms,(periods.get(ms)??0)+1)
        return 0
    }
    function timeEndPeriod(ms){
        const count=periods.get(ms)
        if(!count)return noCanDo
        if(count===1)periods.delete(ms)
        else periods.set(ms,count-1)
        return 0
    }
    function timeSetEvent(delay,resolution,callback,user,flags){
        if(!valid(delay)||!Number.isInteger(resolution)||resolution<0||resolution>max||
           (flags!==0&&flags!==1)||!callback||!accept(callback))return 0
        do {serial=(serial+1)>>>0} while(!serial||timers.has(serial))
        timers.set(serial,{callback,user,delay,resolution,periodic:flags===1,due:now()+delay})
        return serial
    }
    function timeKillEvent(id){return timers.delete(id)?0:noCanDo}
    function deadline(){
        let next=Infinity
        for(const t of timers.values())next=Math.min(next,t.due)
        return next
    }
    function pump(){
        if(running)throw Error('recursive multimedia timer pump')
        const instant=now()
        let count=0
        running=true
        try {
            // Preserve phase but coalesce periods missed during a long pause.
            // A callback may cancel a later one or register a new timer.
            const due=Array.from(timers).filter(([,t])=>t.due<=instant)
            due.sort((a,b)=>a[1].due-b[1].due)
            for(const [id,t] of due){
                if(timers.get(id)!==t)continue
                if(!t.periodic)timers.delete(id)
                else t.due+=(1+Math.floor((instant-t.due)/t.delay))*t.delay
                dispatch(t.callback,id,0,t.user,0,0)
                count++
            }
        } finally {running=false}
        return count
    }
    return {timeGetDevCaps,timeBeginPeriod,timeEndPeriod,timeSetEvent,timeKillEvent,
            deadline,pump,periodRequests:ms=>periods.get(ms)??0}
}
