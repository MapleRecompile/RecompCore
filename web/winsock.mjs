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
                if(i===1&&!socket.writeClosed||i===0&&socket.queue.length)put(ptr+4+4*n++,fd)
            }
            put(ptr,n)
            count+=n
        }
        return count
    }
    return {ms,ready,readable:lists[0].length>0}
}

// A connected offline datagram socket is still a local queue. No host
// connection, resolver, LAN discovery or transport is used by this path.
export function coreUdpPeer(socket,view,address,size,freePort){
    if(!socket?.udp)return 10038
    if((size|0)<16||!coreSocketSpan(view,address,16))return 10014
    if(view.getUint16(address,true)!==2)return 10047
    const addr=view.getUint32(address+4,true),port=view.getUint16(address+2)
    if(!addr){
        delete socket.peer
        return 0
    }
    if(addr!==0x0100007f)return 10051
    if(!port)return 10049
    const bound=socket.port||freePort()
    if(!bound)return 10048
    socket.queue=socket.queue.filter(packet=>packet.port===port&&packet.addr===addr)
    socket.port=bound
    socket.peer={addr,port}
    return 0
}

export function coreUdpShutdown(socket,how){
    if(!socket?.udp)return 10038
    if(how!==0&&how!==1&&how!==2)return 10022
    if(!socket.peer)return 10057
    if(how!==1){socket.readClosed=true;socket.queue.length=0}
    if(how!==0)socket.writeClosed=true
    return 0
}

// Legacy Winsock x86 protoent and servent use 32-bit guest pointers.
// Keep a small fixed database independent of host network configuration.
export function coreSocketDatabase(api,a,b,{guest,view,put,buffer,error}){
    const text=p=>{
        if(!coreSocketSpan(guest,p,1))return null
        const bytes=guest.subarray(p,p+256),end=bytes.indexOf(0)
        return end<0?null:String.fromCharCode(...bytes.subarray(0,end)).toLowerCase()
    }
    const fail=code=>{error(code);return 0}
    const protocol=api==='getprotobyname',byPort=api==='getservbyport'
    const name=byPort?'':text(a),transport=protocol||!b?'':text(b)
    if(name===null||transport===null)return fail(10014)
    const services=[['domain',53,'udp'],['domain',53,'tcp'],['http',80,'tcp'],['https',443,'tcp']]
    const port=(a&255)<<8|(a>>>8)&255
    const entry=protocol?[['tcp',6],['udp',17]].find(e=>e[0]===name):
        services.find(([n,p,t])=>(byPort?p===port:n===name)&&(!transport||transport===t))
    if(!entry)return fail(11004)
    const out=buffer(protocol?'protoent':'servent',48)
    guest.fill(0,out,out+48)
    put(out,out+20);put(out+4,out+16)
    view.setUint16(out+8,entry[1],protocol)
    guest.set(new TextEncoder().encode(entry[0]),out+20)
    if(!protocol){
        put(out+12,out+36)
        guest.set(new TextEncoder().encode(entry[2]),out+36)
    }
    return out
}
