export function bands(bytes,previous,pitch) {
    if(!previous) return [[0,bytes.length/pitch]]
    const ranges=[]
    for(let i=0;i<bytes.length;i+=pitch){
        for(let j=i;j<i+pitch;j++) if(bytes[j]!==previous[j]){
            const last=ranges.at(-1),y=i/pitch
            if(last && last[0]+last[1]===y) last[1]++
            else ranges.push([y,1])
            break
        }
    }
    return ranges
}
