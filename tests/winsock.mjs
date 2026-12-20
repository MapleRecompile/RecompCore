import assert from 'node:assert/strict'
import {coreSocketStartup,coreSocketSpan,coreSocketSelect} from '../web/winsock.mjs'
const guest=new Uint8Array(1024),v=new DataView(guest.buffer)
const get=p=>v.getUint32(p,true),put=(p,x)=>v.setUint32(p,x,true)
assert.equal(coreSocketSpan(guest,0,4),false)
assert.equal(coreSocketSpan(guest,1020,4),true)
assert.equal(coreSocketSpan(guest,1021,4),false)
guest.fill(0xcc)
assert.equal(coreSocketStartup(guest,put,0x202,625),10014)
assert.equal(coreSocketStartup(guest,put,0,624),10092)
assert(guest.every(b=>b===0xcc))
for(const [request,selected] of [[1,1],[0x301,0x101],[0x102,0x102],[0x302,0x202]]){
    assert.equal(coreSocketStartup(guest,put,request,624),0)
    assert.equal(get(624),0x2020000+selected)
    assert.equal(get(624+390),request&1?(65467<<16|128)>>>0:0)
    assert.equal(guest[623],0xcc)
}
const sockets=new Map([[7,{udp:true,queue:[]}],[8,{udp:true,queue:[]}]])
const select=(timeout=0)=>coreSocketSelect(guest,get,put,k=>sockets.get(k),[4,20,0],timeout)
put(4,2);put(8,7);put(12,8);put(20,1);put(24,9)
assert.equal(select().error,10038)
assert.equal(get(4),2)
put(20,0);put(40,0);put(44,1000000)
assert.equal(select(40).error,10022)
assert.equal(select(1020).error,10014)
put(44,12500)
const pending=select(40)
assert.equal(pending.ms,12.5)
assert.equal(pending.ready(),0)
assert.equal(get(4),0)
sockets.get(8).queue.push(1)
assert.equal(pending.ready(),1)
assert.equal(get(8),8)
sockets.set(7,{udp:true,queue:[]})
assert.equal(pending.ready(),-1)
assert.equal(get(4),1)

import {coreUdpPeer,coreUdpShutdown,coreSocketDatabase} from '../web/winsock.mjs'
import {serialize,deserialize} from 'node:v8'
{
    const addr=0x0100007f,port=9000
    const socket={udp:true,queue:[{addr,port},{addr,port:7},{addr:1,port}]}
    v.setUint16(96,2,true);v.setUint16(98,port);put(100,addr)
    assert.equal(coreUdpPeer(socket,v,96,16,()=>8000),0)
    assert.deepEqual(socket.queue,[{addr,port}])
    assert.equal(coreUdpShutdown(socket,1),0)
    const saved=deserialize(serialize(socket))
    sockets.set(7,saved)
    put(4,1);put(8,7);put(20,1);put(24,7)
    assert.equal(select().ready(),1)
    assert.equal(get(20),0)
    assert.equal(coreUdpShutdown(saved,0),0)
    assert.deepEqual(saved.queue,[])
    put(100,0)
    assert.equal(coreUdpPeer(saved,v,96,16,()=>0),0)
    assert.equal(saved.peer,undefined)
    assert.equal(coreUdpShutdown(saved,2),10057)
}
{
    let last
    const db=(api,a,b)=>coreSocketDatabase(api,a,b,{guest,view:v,put,
        buffer:key=>key==='protoent'?256:320,error:code=>last=code})
    guest.set([85,68,80,0],120)
    assert.equal(db('getprotobyname',120),256)
    assert.equal(v.getUint16(264,true),17)
    assert.equal(db('getservbyport',53<<8,120),320)
    assert.equal(v.getUint16(328),53)
    assert.equal(get(332),356)
    assert.equal(get(256),276)
    assert.equal(db('getprotobyname',guest.length),0)
    assert.equal(last,10014)
}

import {coreLoopbackStreams} from '../web/winsock.mjs'
{
    const guest=new Uint8Array(140000),view=new DataView(guest.buffer),handles=new Map()
    const get=p=>view.getUint32(p,true),put=(p,x)=>view.setUint32(p,x,true)
    let serial=1,code
    const stream=coreLoopbackStreams({guest,view,get,put,handles,next:()=>serial++,error:e=>code=e})
    const call=stream.dispatch,listener=stream.open(),client=stream.open()
    put(4,2);put(8,0x0100007f)
    assert.equal(call('bind',listener,4,16),0)
    assert.equal(call('listen',listener,2),0)
    view.setUint16(6,handles.get(listener).port)
    assert.equal(call('connect',client,4,16),0)
    const server=call('accept',listener,0,0)
    assert(handles.has(server))
    const writable=()=>{
        put(32,1);put(36,client)
        return coreSocketSelect(guest,get,put,k=>handles.get(k),[0,32,0],0).ready()
    }
    const src=128,dst=70000
    for(let i=0;i<65536;i++)guest[src+i]=i%251
    assert.equal(call('send',client,src,65537,0),65536)
    assert.equal(writable(),0)
    assert.equal(call('send',client,src,1,0),-1)
    assert.equal(code,10035)
    assert.equal(call('recv',server,dst,65530,0),65530)
    assert.deepEqual(guest.slice(dst,dst+65530),guest.slice(src,src+65530))
    assert.equal(writable(),1)
    assert.equal(call('send',client,src,16,0),16)
    for(const flag of [2,0]){
        assert.equal(call('recv',server,dst,32,flag),22)
        assert.deepEqual(guest.slice(dst,dst+6),guest.slice(src+65530,src+65536))
        assert.deepEqual(guest.slice(dst+6,dst+22),guest.slice(src,src+16))
    }
    const pending=stream.open()
    assert.equal(call('connect',pending,4,16),0)
    assert.equal(call('closesocket',listener),0)
    assert.equal(call('recv',pending,dst,1,0),0)
    assert.equal(call('send',pending,src,1,0),-1)
    assert.equal(code,10054)
    assert.equal(call('shutdown',server,0),0)
    assert.equal(writable(),0)
    for(const fd of [pending,server,client])assert.equal(call('closesocket',fd),0)
    assert.equal(handles.size,0)
}
