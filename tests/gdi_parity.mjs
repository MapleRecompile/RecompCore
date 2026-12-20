import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {coreGdi} from '../web/win32.mjs'

const guest=new Uint8Array(65536),view=new DataView(guest.buffer)
const bmi=512,out=704
let serial=512,live=false
const g=coreGdi(guest,new Map(),()=>serial++,size=>{
    assert(!live && size<8192)
    live=true
    return 4096
},base=>{assert(live && base===4096);live=false})
for(const [w,h,bpp] of JSON.parse(readFileSync(0,'utf8'))){
    for(const [i,value] of [40,w,h,1|(bpp<<16)].entries())view.setUint32(bmi+4*i,value,true)
    const dc=g.createDC(0)
    assert(dc)
    assert.equal(g.change(dc,'backgroundMode',1),2)
    assert.equal(g.change(dc,'text',42),0)
    assert.equal(g.change(dc,'text',77),42)
    const bitmap=g.section(dc,bmi,0,out,0,0),bits=view.getUint32(out,true)
    assert(bitmap && bits && !(bits%4096))
    const old=g.select(dc,bitmap)
    assert(old && g.select(dc,old)===bitmap)
    for(const size of [23,24,83,84]){
        guest.fill(0xcc,out,out+85)
        const n=g.describe(bitmap,size,out,false)
        if(n){
            assert.equal(view.getUint32(out+20,true),bits)
            view.setUint32(out+20,0,true)
        }
        console.log(n,Buffer.from(guest.slice(out,out+85)).toString('hex'))
    }
    assert(g.remove(bitmap) && !live)
    assert(g.deleteDC(dc) && !g.deleteDC(dc))
}
