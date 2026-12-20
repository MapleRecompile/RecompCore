// D3DPOOL_MANAGED resources keep their CPU storage when the device copy goes away.
// The owner supplies the same create/upload sequence used after device replacement.
export function coreManagedCopy(create,destroy,locked,unavailable){
    let resident=true
    return {
        get resident(){return resident},
        evict(){
            if(!resident||locked()||unavailable())return
            destroy()
            resident=false
        },
        ensure(){
            if(resident)return true
            if(locked()||unavailable())return false
            create()
            resident=true
            return true
        },
        recreate(){
            if(resident)create()
        },
        dispose(){
            if(resident)destroy()
            resident=false
        }
    }
}
