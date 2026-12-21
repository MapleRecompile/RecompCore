// In-process invariants for time-, address- and scheduling-dependent APIs.
// Keep guest data in the VM. Only counters and a bitmap layout hash leave it.
struct L2State {
    unsigned verified, invalid, unknown, changed_error, zero_key;
    uint32_t layout;
};
static L2State l2_state[TRAMP_MAX];
struct L2Dib { uint32_t id,bits,width,rows,stride,bpp; };
struct L2Sound { uint32_t id,size,rate,align; };
static L2Dib l2_dibs[128];
static L2Sound l2_sounds[128];
static unsigned l2_di,l2_si;

static void l2_check(unsigned idx,uint32_t sp,uint32_t v,uint32_t incoming){
    auto &s=l2_state[idx];
    auto &api=tramps()[idx].name;
    auto a=[&](unsigned i){return rd32(sp+4+4*i);};
    auto check=[&](bool ok){if(ok)++s.verified;else ++s.invalid;};
    auto fold=[&](uint32_t x){s.layout=(s.layout^x)*16777619u;};
    if (get_last_error()!=incoming) ++s.changed_error;
    if(api=="CreateDIBSection" && v && a(3) && gm_valid(a(3),4) && gm_valid(a(1),40)){
        const auto p=rd32(a(3)),info=a(1),w=rd32(info+4),h=rd32(info+8);
        const unsigned rows=(h>>31)?0u-h:h,bpp=rd16(info+14);
        const uint64_t stride=((uint64_t(w)*bpp+31)/32)*4;
        const auto bytes=stride*rows;
        check(w && rows && p && !(p%4096) && bytes<=UINT32_MAX && gm_valid(p,uint32_t(bytes)));
        fold(w);fold(h);fold(bpp);fold(rd32(info+16));
        l2_dibs[l2_di++%128]={v,p,w,rows,uint32_t(stride),bpp};
    }else if(api=="GetObjectA" && (v==24 || v==84) && a(2) && gm_valid(a(2),v)){
        const auto p=a(2);
        for(unsigned j=0;j<l2_di && j<128;++j){
            const auto &d=l2_dibs[(l2_di-1-j)%128];
            if(d.id!=a(0)) continue;
            check(rd32(p+20)==d.bits && rd32(p+4)==d.width && rd32(p+8)==d.rows &&
                  rd32(p+12)==d.stride && rd16(p+18)==d.bpp && a(1)>=v);
            for(unsigned i=0;i<v;++i) if(i<20 || i>=24) fold(rd8(p+i));
            return;
        }
        ++s.unknown;
    }else if((api=="IDirectSound8::CreateSoundBuffer" || api=="IDirectSound::CreateSoundBuffer") &&
             !v && gm_valid(a(1),20) && gm_valid(a(2),4)){
        const auto desc=a(1),fmt=rd32(desc+16);
        if(fmt && gm_valid(fmt,16))l2_sounds[l2_si++%128]={rd32(a(2)),rd32(desc+8),rd32(fmt+4),rd16(fmt+12)};
    }else if(api=="IDirectSoundBuffer::GetCurrentPosition" && !v){
        for(unsigned j=0;j<l2_si && j<128;++j){
            const auto &b=l2_sounds[(l2_si-1-j)%128];
            if(b.id!=a(0) || !b.size || !b.align)continue;
            const bool play=a(1)&&gm_valid(a(1),4),write=a(2)&&gm_valid(a(2),4);
            const auto x=play?rd32(a(1)):0,y=write?rd32(a(2)):0;
            const auto lead=b.rate*b.align/100;
            check((play||write) && x<=b.size && y<b.size &&
                  (!play || !write || y==(x+lead-lead%b.align)%b.size));
            if(play&&write)++s.layout;
            return;
        }
        ++s.unknown;
    }else if(api=="lstrcpyA" && a(0) && a(1)){
        unsigned i=0;
        while(i<65536 && gm_valid(a(1),i+1) && rd8(a(1)+i))++i;
        check(i<65536 && gm_valid(a(1),i+1) && gm_valid(a(0),i+1) &&
              v==a(0) && !std::memcmp(g_mem+a(0),g_mem+a(1),i+1));
    }else if(api=="GetKeyState"){
        check((a(0)<256 && (v==0 || v==0xff80)) || !v);
    }else if(api=="ImmNotifyIME"){
        check(v<=1);
    }else if(api=="WaitForSingleObject"){
        check(v==0 || v==128 || v==258 || v==UINT32_MAX);
    }else if(api=="MsgWaitForMultipleObjects"){
        check(v<=a(0) || (v>=128 && v-128<a(0)) || v==258 || v==UINT32_MAX);
    }else if(api=="recv"){
        check(v==UINT32_MAX || (!v || (v<=a(2) && a(1) && gm_valid(a(1),v))));
    }else if(api=="RegCloseKey"){
        if(!a(0))++s.zero_key;
        check(!v || v==6);
    }else if(api=="Sleep" || api=="GetTickCount"){
        check(get_last_error()==incoming);
    }else if(api=="EncodePointer"){
        // For a fixed process cookie, the same input must always encode identically.
        static uint32_t inputs[64],outputs[64],n;
        for(unsigned i=0;i<n;++i){
            if(inputs[i]==a(0)){check(outputs[i]==v);return;}
            if(outputs[i]==v){check(false);return;}
        }
        if(n<64){inputs[n]=a(0);outputs[n++]=v;}
        ++s.unknown;
    }else ++s.unknown;
}
