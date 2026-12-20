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
