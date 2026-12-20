import assert from 'node:assert/strict'
import {execFileSync} from 'node:child_process'
import {mkdtempSync,rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {fileURLToPath} from 'node:url'
import {signalMany} from '../web/wait.mjs'

const expected=[]
for(const all of [0,1])for(let mask=0;mask<8;mask++){
    const objects=[
        {kind:'CreateEventA',signaled:!!(mask&1)},
        {kind:'CreateMutexA',locked:mask&2?0:1,owner:8,abandoned:!!(mask&2)},
        {kind:'CreateSemaphoreA',count:mask&4?1:0}]
    const result=signalMany(objects,7,all)??258
    const [event,mutex,sem]=objects
    const left=+event.signaled+2*+mutex.abandoned+4*sem.count
    expected.push([all,mask,result,left].join(' '))
    if(all&&mask!==7)assert.equal(left,mask)
    if(!all&&mask===6)assert.equal(result,129)
}
const tmp=mkdtempSync(join(tmpdir(),'core-wait-'))
try{
    const path=join(tmp,'wait.js')
    execFileSync('em++',['-std=c++20',fileURLToPath(new URL('wait_driver.cpp',import.meta.url)),
        '-sENVIRONMENT=node','-o',path])
    const actual=execFileSync(process.execPath,[path],{encoding:'utf8'}).trim().split('\n')
    assert.deepEqual(actual,expected)
}finally{rmSync(tmp,{recursive:true,force:true})}

import {finishGuestThread,signal} from '../web/wait.mjs'
{
    const task=id=>({kind:'thread',id,local:new Uint8Array(64),saved:new Uint8Array(64)})
    const main=task(1),peer=task(2),worker=task(3),tasks=[main,peer,worker]
    const cleaned=[]
    const finish=t=>finishGuestThread(tasks,peer,t,-1,id=>cleaned.push(id))
    for(const wrong of [null,{kind:'CreateEventA'},task(4)])assert.equal(finish(wrong),6)
    assert.equal(finish(main),50)
    assert.deepEqual(cleaned,[])
    worker.wait={test(){throw Error('cancelled wait resumed')}}
    assert.equal(finish(worker),0)
    assert.equal(worker.wait,null)
    assert.equal(worker.code,0xffffffff)
    assert.equal(worker.saved,null)
    assert.equal(worker.local,null)
    assert.deepEqual(tasks,[main,peer])
    assert.equal(finish(worker),5)
    assert.equal(signal(worker,1),0)
    const event={kind:'CreateEventA',signaled:false}
    assert.equal(signalMany([event,worker],1,false),1)
    assert.equal(signalMany([event,worker],1,true),undefined)
    event.signaled=true
    assert.equal(signalMany([event,worker],1,true),0)
    assert.equal(signal(worker,1),0)
    assert.equal(finish(peer),0)
    assert.equal(tasks.indexOf(peer),1)
    assert.deepEqual(cleaned,[3,2])
}

import {notifyObjectWaiters,pollObjectWait} from '../web/wait.mjs'
{
    const event={kind:'CreateEventA',signaled:true}
    const sem={kind:'CreateSemaphoreA',count:0}
    const waiting=(id,order,objects)=>({id,wait:{objects,order,deadline:10,timedOut:258,
        test:owner=>signalMany(objects,owner,true)}})
    const young=waiting(1,3,[event]),old=waiting(2,2,[event]),all=waiting(3,1,[event,sem])
    const tasks=[young,old,all,{id:4,wait:{test(){assert.fail('unrelated socket')}}}]
    notifyObjectWaiters(tasks,event,()=>1)
    assert.equal(old.wait.completed,0)
    assert.equal(young.wait.completed,undefined)
    assert.equal(all.wait.completed,undefined)
    assert(!event.signaled)
    sem.count=1
    notifyObjectWaiters(tasks,sem,()=>2)
    assert.equal(sem.count,1)
    event.signaled=true
    notifyObjectWaiters(tasks,event,()=>3)
    assert.equal(sem.count,0)
    assert(!event.signaled)
    assert.equal(pollObjectWait(all,()=>20),0)
    assert.equal(pollObjectWait(old,()=>20),0)
    event.signaled=true
    notifyObjectWaiters(tasks,event,()=>20)
    assert.equal(pollObjectWait(young,()=>20),258)
    assert(event.signaled)
}

// The same guest object can appear under distinct handle numbers.
import {coreOpenSync,coreCloseSync,coreReleaseSemaphore} from '../web/win32.mjs'
{
    const handles=new Map()
    let serial=0
    const open=(kind,initial,expected)=>coreOpenSync(handles,()=>++serial,kind,'shared',
        ()=>initial,error=>assert.equal(error,expected))
    const a=open('CreateSemaphoreA',{count:1,max:3},0)
    const b=open('CreateSemaphoreA',{count:0,max:1},183)
    const objects=[handles.get(a),handles.get(b)]
    const task={id:1,wait:{objects,deadline:Infinity,test:id=>signalMany(objects,id,true)}}
    assert.equal(pollObjectWait(task),undefined)
    assert.equal(handles.get(b).count,1)
    assert.equal(coreReleaseSemaphore(handles.get(b),1),0)
    notifyObjectWaiters([task],handles.get(b))
    assert.equal(task.wait.completed,0)
    assert.equal(handles.get(a).count,0)
    assert(coreCloseSync(handles,a) && !coreCloseSync(handles,a))
    assert.equal(handles.get(b).refs,1)
    assert(coreCloseSync(handles,b))
    const e=open('CreateEventA',{manual:false,signaled:true},0)
    const f=open('CreateEventA',{manual:true,signaled:false},183)
    assert.equal(signalMany([handles.get(e),handles.get(f)],1,true),undefined)
    assert.equal(signalMany([handles.get(f)],1,false),0)
}
