export function coreMouseButton(index, extended=false) {
    if (index===1) return 2
    if (index===2) return 1
    if (index===0 || (extended && (index===3 || index===4))) return index
}
