const bytes=Uint8Array.from(atob(inputs.data),c=>c.charCodeAt(0))
const canvas=document.createElement('canvas')
canvas.width=canvas.height=1
document.body.append(canvas)
const ctx=canvas.getContext('2d')
let compiled
const results=await replay({name:inputs.scene,seed:inputs.seed,closeTimeoutMs:inputs.injection==='close'?100:5000,
    timeoutMs:inputs.injection==='timeout'?100:10000,steps:[{
    input:[{type:'keydown',key:'Enter'},{type:'mousedown',button:0}],
    check:s=>s.value===inputs.expected && s.pixel===(inputs.expected+(inputs.injection==='pixel'?1:0))%256 && s.audio
}]},async(mode,signal,fault)=>{
    compiled??=await WebAssembly.compile(bytes)
    const app=await WebAssembly.instantiate(compiled)
    const audio=new OfflineAudioContext(1,256,44100)
    const oscillator=audio.createOscillator()
    oscillator.connect(audio.destination)
    oscillator.start()
    let key=false,value,worker,url
    canvas.addEventListener('keydown',e=>key=e.key==='Enter',{signal})
    canvas.addEventListener('mousedown',e=>{
        if(!key||e.button!==0)return
        value=app.exports.evaluate(inputs.pc)>>>0
        ctx.fillStyle='rgb('+value%256+',0,0)'
        ctx.fillRect(0,0,1,1)
    },{signal})
    window.addEventListener('error',fault,{signal})
    return {
        loadedBytes:bytes,ready(){
            if(inputs.injection==='worker'){
                url=URL.createObjectURL(new Blob(["throw Error('injected worker failure')"],{type:'text/javascript'}))
                worker=new Worker(url)
                worker.onerror=event=>{event.preventDefault();fault(event)}
                return new Promise(()=>{})
            }
            if(inputs.injection==='timeout')return new Promise(()=>{})
            ctx.clearRect(0,0,1,1)
        },
        input(events){
            for(const e of events)canvas.dispatchEvent(e.type==='keydown'
                ?new KeyboardEvent(e.type,e):new MouseEvent(e.type,e))
        },
        async observe(){
            const pcm=await audio.startRendering()
            return {value,pixel:ctx.getImageData(0,0,1,1).data[0],audio:pcm.getChannelData(0).some(x=>x!==0)}
        },
        close(){
            oscillator.disconnect()
            worker?.terminate()
            if(url)URL.revokeObjectURL(url)
            if(inputs.injection==='close'&&mode==='warm')return new Promise(()=>{})
        }
    }
},inputs.sha)
return results
