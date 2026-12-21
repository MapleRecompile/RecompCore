// Sample the first four normal returns for each trampoline. Preserve the stack
// checks on every call. Emit only at shutdown so worker-thread samples survive.
if (slot.returned<=4) {
    const unsigned pos=s11_next.fetch_add(1);
    if(pos>=4096)std::abort();
    auto &sample=s11_media[pos];
    sample.idx=idx;
    sample.thread=thread;
    sample.pop=pop;
    sample.result=c->r[R_EAX];
    sample.error=get_last_error();
    sample.order=slot.returned;
    auto a=[&](unsigned i){return rd32(sp+4+4*i);};
    auto mix=[&](uint32_t addr,uint32_t len){
        if (!addr || !len) return;
        if (!gm_valid(addr,len)) std::abort();
        sample.bytes+=len;
        for(uint32_t i=0;i<len;++i) sample.hash=(sample.hash^g_mem[addr+i])*1099511628211ULL;
    };
    const auto &api=tramps()[idx].name;
    if (sample.result) {
        if (api=="GetTextMetricsW") mix(a(1),60);
        if (api=="GetTextMetricsA") mix(a(1),56);
        if (api=="GetTextExtentPoint32A" || api=="GetTextExtentPoint32W") mix(a(3),8);
        if (api=="GetObjectA" && a(2) && sample.result<=a(1)) mix(a(2),sample.result);
        if (api=="CreateDIBSection") mix(a(3),4);
    } else {
        if (api=="IDirectSoundBuffer::GetCurrentPosition") {mix(a(1),4);mix(a(2),4);}
        if (api=="IDirectSoundBuffer::GetStatus" || api=="IDirectSoundBuffer::GetVolume") mix(a(1),4);
        if (api=="IDirectSoundBuffer::Lock") {mix(a(4),4);mix(a(6),4);}
        if (api=="midiOutOpen") mix(a(0),4);
    }
}
