export function coreFileTime(ms) {
    return (BigInt(ms) + 11644473600000n) * 10000n
}
export function coreSeek32(file, distance, origin) {
    const pos = (origin===2 ? file.f.size : origin===1 ? file.pos : 0) + (distance|0)
    if(pos<0) throw Error('negative seek')
    return pos
}
export function coreDigit(c) { return +(c>=48 && c<=57) }
export function coreSpace(c) { return +(c===32 || c>=9 && c<=13) }
