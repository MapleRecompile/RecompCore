import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {CoreTLS} from '../web/win32.mjs'

let thread
const errors=[0,91,92]
const tls=new CoreTLS(()=>thread,n=>errors[thread]=n)
const methods={Alloc:'alloc',Free:'free',GetValue:'get',SetValue:'set'}
const lines=readFileSync(new URL('tls_steps.inc',import.meta.url),'utf8').trim().split('\n')
for(const line of lines){
    if(line.startsWith('//'))continue
    const [,tid,op,...values]=/^TLS_STEP\(([12]),(\w+),(\d+),(\d+),(\d+),(\d+),(\d+),(\d+)\)$/.exec(line)
    const [slot,value,expected,error,main,worker]=values.map(Number)
    thread=Number(tid)
    const eax=tls[methods[op]](slot,value)
    const read=id=>tls.slots.get(0)?.get(id)??0
    assert.deepEqual([eax,errors[thread],read(1),read(2)],[expected,error,main,worker],line)
}
assert.equal(tls.slots.size,0)
