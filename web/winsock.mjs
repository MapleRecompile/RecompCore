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
            if(!socket?.udp&&!socket?.tcp)return {error:10038}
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
                const canRead=socket.tcp?(socket.pending?.length||socket.bytes||socket.eof):socket.queue.length
                const canWrite=!socket.writeClosed&&(!socket.tcp||
                    socket.peer&&!socket.peer.readClosed&&socket.peer.bytes<socket.capacity)
                if(i===1&&canWrite||i===0&&canRead)put(ptr+4+4*n++,fd)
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

// Stream endpoints are paired in this guest only. No host sockets or LAN hooks.
export function coreLoopbackStreams({guest,view,get,put,handles,next,error}){
    const loop=0x0100007f,capacity=65536
    const span=(p,n)=>coreSocketSpan(guest,p,n)
    const socket=()=>({tcp:true,addr:0,port:0,bytes:0,head:0,capacity})
    function add(sock){
        const id=next()
        handles.set(id,sock)
        return id
    }
    function bind(sock,addr,port){
        if(sock.port)return 10022
        if(addr&&addr!==loop)return 10049
        const used=new Set()
        for(const h of handles.values())if(h?.tcp)used.add(h.port)
        if(!port){
            port=49152
            while(port<=65535&&used.has(port))port++
        }
        if(port>65535||used.has(port))return 10048
        sock.addr=addr
        sock.port=port
        return 0
    }
    function close(sock){
        sock.readClosed=sock.writeClosed=true
        sock.bytes=0
        sock.data=null
        if(sock.pending){
            for(const child of sock.pending)close(child)
            sock.pending.length=0
        }
        if(sock.peer)sock.peer.eof=true
    }
    function dispatch(api,id,b,c,d){
        const h=handles.get(id)
        const fail=code=>{error(code);return -1}
        function address(target){
            if(!span(c,4)||!span(b,16)||(get(c)|0)<16)return fail(10014)
            guest.fill(0,b,b+16)
            put(b,2);view.setUint16(b+2,target.port);put(b+4,target.addr);put(c,16)
            return 0
        }
        switch(api){
        case 'bind':case 'connect':{
            if((c|0)<16||!span(b,16))return fail(10014)
            if(view.getUint16(b,true)!==2)return fail(10047)
            const addr=get(b+4),port=view.getUint16(b+2)
            if(api==='bind'){
                const code=bind(h,addr,port)
                return code?fail(code):0
            }
            if(h.peer)return fail(10056)
            if(h.pending)return fail(10022)
            if(addr!==loop)return fail(10051)
            let server
            for(const s of handles.values())if(s?.tcp&&s.pending&&s.port===port){server=s;break}
            if(!server||server.pending.length>=server.backlog)return fail(10061)
            if(!h.port){
                const code=bind(h,loop,0)
                if(code)return fail(code)
            }
            h.addr=loop
            h.peer={...socket(),addr:loop,port,peer:h,nonblocking:server.nonblocking}
            server.pending.push(h.peer)
            return 0
        }
        case 'listen':
            if(!h.port)return fail(10022)
            if(h.peer)return fail(10056)
            h.pending??=[]
            h.backlog=Math.min(128,Math.max(1,b|0))
            return 0
        case 'accept':
            if(!h.pending)return fail(10022)
            if(!h.pending.length)return fail(10035)
            if(b&&address(h.pending[0].peer)<0)return -1
            return add(h.pending.shift())
        case 'getsockname':return h.port?address(h):fail(10022)
        case 'getpeername':return h.peer?address(h.peer):fail(10057)
        case 'ioctlsocket':
            if(!span(c,4))return fail(10014)
            if(b===0x8004667e)h.nonblocking=!!get(c)
            else if(b===0x4004667f)put(c,h.bytes)
            else return fail(10022)
            return 0
        case 'shutdown':
            if(!h.peer)return fail(10057)
            if(b>2)return fail(10022)
            if(b!==1){h.readClosed=true;h.data=null;h.bytes=0}
            if(b!==0){h.writeClosed=true;h.peer.eof=true}
            return 0
        case 'send':case 'recv':{
            if(!h.peer)return fail(10057)
            const sending=api==='send',dest=sending?h.peer:h
            if(sending?h.writeClosed:h.readClosed)return fail(10058)
            if((c|0)<0||c&&!span(b,c))return fail(10014)
            if(d&&(sending||d!==2))return fail(10045)
            if(!c)return 0
            if(sending&&dest.readClosed)return fail(10054)
            const n=Math.min(c,sending?capacity-dest.bytes:dest.bytes)
            if(!n)return !sending&&h.eof?0:fail(10035)
            const start=(dest.head+(sending?dest.bytes:0))%capacity
            const first=Math.min(n,capacity-start)
            if(sending){
                dest.data??=new Uint8Array(capacity)
                dest.data.set(guest.subarray(b,b+first),start)
                dest.data.set(guest.subarray(b+first,b+n))
                dest.bytes+=n
            }else{
                guest.set(dest.data.subarray(start,start+first),b)
                guest.set(dest.data.subarray(0,n-first),b+first)
                if(!d){dest.head=(start+n)%capacity;dest.bytes-=n}
            }
            return n
        }
        case 'closesocket':close(h);handles.delete(id);return 0
        default:return fail(10045)
        }
    }
    return {open:()=>add(socket()),dispatch}
}
