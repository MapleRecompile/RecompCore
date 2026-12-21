// Use a private pipe to the child process. No debugging port or shared profile.
const {spawn}=require('node:child_process')
const [chrome,profile,url,seconds='40']=process.argv.slice(2)
const child=spawn(chrome,['--headless','--no-first-run','--disable-background-networking',
    '--remote-debugging-pipe','--user-data-dir='+profile,'about:blank'],
    {stdio:['ignore','ignore','inherit','pipe','pipe']})
const pending=new Map()
let id=0, buffer=''
function send(method,params={},sessionId){
    return new Promise((resolve,reject)=>{
        pending.set(++id,{resolve,reject})
        child.stdio[3].write(JSON.stringify({method,params,id,sessionId})+'\0')
    })
}
child.stdio[4].setEncoding('utf8').on('data',data=>{
    const messages=(buffer+data).split('\0')
    buffer=messages.pop()
    for(const text of messages){
        const m=JSON.parse(text), p=pending.get(m.id)
        if(!p)continue
        pending.delete(m.id)
        if(m.error)p.reject(Error(m.error.message))
        else p.resolve(m.result)
    }
})
process.exitCode=1
const timeout=setTimeout(()=>{console.error('browser timeout');child.kill('SIGKILL')},Number(seconds)*1000)
child.on('close',()=>clearTimeout(timeout))
async function run(){
    const {targetId}=await send('Target.createTarget',{url:'about:blank'})
    const {sessionId}=await send('Target.attachToTarget',{targetId,flatten:true})
    const call=(method,params)=>send(method,params,sessionId)
    const nav=await call('Page.navigate',{url})
    if(nav.errorText)throw Error(nav.errorText)
    for(;;){
        await new Promise(done=>setTimeout(done,50))
        const {result,exceptionDetails}=await call('Runtime.evaluate',{
            expression:'window.result',awaitPromise:true,returnByValue:true})
        if(exceptionDetails)throw Error(exceptionDetails.exception?.description||exceptionDetails.text)
        if(result.type==='undefined')continue
        console.log(JSON.stringify(result.value))
        process.exitCode=0
        return
    }
}
run().catch(e=>console.error(e)).finally(()=>send('Browser.close'))
