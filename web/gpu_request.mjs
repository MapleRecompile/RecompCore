// WebGPU acquisition cannot be aborted. Release the caller immediately,
// but retain a cleanup path for a device that arrives after cancellation.
export function coreGpuRequest(signal,start,discard){
    return new Promise((resolve,reject)=>{
        if(signal.aborted){reject(signal.reason);return}
        const cancel=()=>reject(signal.reason)
        signal.addEventListener('abort',cancel,{once:true})
        const finish=()=>signal.removeEventListener('abort',cancel)
        let request
        try{request=start()}catch(error){finish();reject(error);return}
        Promise.resolve(request).then(value=>{
            finish()
            if(signal.aborted)discard?.(value)
            else resolve(value)
        },error=>{finish();reject(error)})
    })
}
