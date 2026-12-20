// Winsock 2 on 32-bit Windows. fd_set uses a count followed by SOCKET words.
export function coreSocketSpan(bytes,p,n){
    return Number.isInteger(p)&&p>0&&Number.isInteger(n)&&n>=0&&p<=bytes.byteLength-n
}

export function coreSocketStartup(guest,put,version,out){
    if(!coreSocketSpan(guest,out,400))return 10014
    const major=version&255,minor=(version>>>8)&255
    if(!major)return 10092
    const selected=major===1?(minor?0x101:1):major>2?0x202:2+(Math.min(minor,2)<<8)
    guest.fill(0,out,out+400)
    put(out,(0x202<<16)|selected)
    guest.set(new TextEncoder().encode('Offline loopback'),out+4)
    if(major===1)put(out+390,(65467<<16)|128)
    return 0
}

// Snapshot all input sets before writing any result. Invalid descriptors
// and malformed timeouts must leave every set untouched.
export function coreSocketSelect(guest,get,put,lookup,sets,timeout){
    const span=(p,n)=>coreSocketSpan(guest,p,n)
    let ms=Infinity
    if(timeout){
        if(!span(timeout,8))return {error:10014}
        const sec=get(timeout)|0,usec=get(timeout+4)|0
        if(sec<0||usec<0||usec>=1000000)return {error:10022}
        ms=sec*1000+usec/1000
    }
    const lists=[]
    let total=0
    for(const ptr of sets){
        const sockets=[]
        lists.push(sockets)
        if(!ptr)continue
        if(!span(ptr,4))return {error:10014}
        const count=get(ptr)
        if(!span(ptr,4+count*4))return {error:10014}
        for(let i=0;i<count;i++){
            const fd=get(ptr+4+i*4),socket=lookup(fd)
            if(!socket?.udp)return {error:10038}
            sockets.push({fd,socket})
        }
        total+=count
    }
    if(!total)return {error:10022}
    function ready(){
        for(const list of lists)for(const {fd,socket} of list)if(lookup(fd)!==socket)return -1
        let count=0
        for(let i=0;i<sets.length;i++){
            const ptr=sets[i]
            if(!ptr)continue
            let n=0
            for(const {fd,socket} of lists[i]){
                if(i===1||i===0&&socket.queue.length)put(ptr+4+4*n++,fd)
            }
            put(ptr,n)
            count+=n
        }
        return count
    }
    return {ms,ready,readable:lists[0].length>0}
}
