export function coreRead(stream,output,peek=false) {
    let n=0
    for(const chunk of stream.queue){
        const part=chunk.subarray(0,output.length-n)
        output.set(part,n)
        n+=part.length
        if(n===output.length) break
    }
    if(!peek){
        stream.available-=n
        let left=n
        while(left){
            if(left<stream.queue[0].length){
                stream.queue[0]=stream.queue[0].subarray(left)
                break
            }
            left-=stream.queue.shift().length
        }
    }
    return n
}
