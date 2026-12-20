import {readFileSync} from 'node:fs'
import {coreConvertText} from '../web/win32.mjs'

const bytes=Buffer.alloc(8192),view=new DataView(bytes.buffer,bytes.byteOffset,bytes.length)
for(const [direction,cp,flags,size,limit,def,used] of JSON.parse(readFileSync(0,'utf8'))){
    bytes.fill(0xcc)
    for(let i=0;i<256;i++)bytes[1024+i]=i
    if(coreConvertText(view,false,cp,0,1024,256,1536,256,0,0,()=>{})!==256)throw Error(String(cp))
    if(size!==256){
        bytes.set([65,98,0],1024)
        view.setUint16(1536,65,true)
        view.setUint16(1538,def?0x4e2d:98,true)
        view.setUint16(1540,0,true)
    }
    bytes[900]=33
    let error=77
    const result=coreConvertText(view,!!direction,cp,flags,direction?1536:1024,size,
        limit?2200:0,limit,def?900:0,used?904:0,e=>error=e)
    console.log(result,error,view.getUint32(904,true),bytes.toString('hex',2199,2713))
}
