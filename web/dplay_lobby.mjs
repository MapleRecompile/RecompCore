// Local process launched without a DirectPlay lobby. The adapter supplies
// guest addresses for the COM slots used by its reviewed code.
import {coreCom} from './com.mjs'

const interfaces={
    IUnknown:['0000000000000000c000000000000046'],
    IDirectPlayLobbyA:['706ac62667b3cf11a02400aa006157ac','IUnknown'],
    IDirectPlayLobby2A:['80afb41b03a3d0119c4f00a0c905425e','IDirectPlayLobbyA'],
    IDirectPlayLobby3A:['9124b72d2c65d111a7a80000f803abfc','IDirectPlayLobby2A']
}

export function coreDirectPlayLobby({guest,span,alloc,release,method}){
    const view=new DataView(guest.buffer,guest.byteOffset,guest.byteLength)
    const put=(p,n)=>view.setUint32(p,n,true)
    const com=coreCom({guest,span,put,interfaces})
    const invalid=0x80070057
    function DirectPlayLobbyCreateA(provider,out,outer,data,size){
        if(!span(out,4))return invalid
        put(out,0)
        if(outer)return 0x80040110
        if(provider||data||size)return invalid
        const count=19,bytes=4*(count+1)
        const p=alloc(bytes)
        if(!p)return 0x8007000e
        if(!span(p,bytes))throw Error('invalid DirectPlay lobby allocation')
        put(p,p+4)
        for(let i=0;i<count;i++)put(p+4+4*i,method(i)??0)
        com.register(p,'IDirectPlayLobby3A')
        com.objects.get(p).dispose=()=>release(p)
        put(out,p)
        return 0
    }
    function LobbyGetConnectionSettings(p,app,settings,size){
        if(!com.objects.has(p))throw Error('invalid COM receiver')
        if(app||!span(size,4))return invalid
        // No connection record exists for the current process, even if a
        // caller supplies a buffer. Leave both outputs untouched.
        return 0x8877042e // DPERR_NOTLOBBIED
    }
    return {DirectPlayLobbyCreateA,LobbyQueryInterface:com.query,LobbyRelease:com.drop,
            LobbyAddRef:com.retain,LobbyGetConnectionSettings}
}
