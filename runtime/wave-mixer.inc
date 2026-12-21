// Compiled inside waveout.cpp. One destination and one source share the
// guest PCM endpoint. Both controls are uniform across the stereo pair.
int gain(const Wave &w);
namespace pcm_mixer {
constexpr uint32_t volume=0x50030001, mute=0x20010002;
constexpr uint32_t destination=0x101, source=0x102;
struct Level {
    uint32_t amplitude=65535;
    bool muted=false;
};
Level levels[2];
std::map<uint32_t,bool> handles;
uint32_t next_handle=0x4d580001;

double scale() {
    if (levels[0].muted || levels[1].muted) return 0;
    return (levels[0].amplitude/65535.0)*(levels[1].amplitude/65535.0);
}
void reset() {
    handles.clear();
    for (auto &level:levels) level=Level{};
}
bool valid(uint32_t p,uint32_t n) { return p && gm_valid(p,n); }
uint32_t object(uint32_t h,uint32_t flags) {
    switch (flags&0xf0000000u) {
    case 0: return !h || handles.count(h)?0:2;
    case 0x80000000: return handles.count(h)?0:5;
    case 0x10000000: return !h || h==UINT32_MAX?0:2;
    case 0x90000000: return get(h)?0:5;
    default: return 10;
    }
}
void apply_levels() {
    for (auto &entry:waves) {
        auto &wave=*entry.second;
        if (wave.started) host_audio_set_volume(wave.channel,gain(wave));
    }
}

// A single virtual auxiliary input controls the wave source. AUXCAPS_VOLUME
// advertises a uniform gain, so auxSetVolume consumes the low word only.
struct AuxDevice { const char *name; Level *level; };
constexpr AuxDevice aux_devices[]={{"ReMaple PCM Source",&levels[1]}};
const AuxDevice *aux_device(uint32_t id) {
    if (id==UINT32_MAX) id=0;
    return id<std::size(aux_devices)?&aux_devices[id]:nullptr;
}
void aux_count(X86 *c) { set_eax(c,std::size(aux_devices)); }
void aux_caps(X86 *c) {
    auto *device=aux_device(arg(c,0));
    if (!device) return set_eax(c,2);
    const auto out=arg(c,1),size=arg(c,2);
    const uint32_t n=size<48?size:48;
    if (!n || !valid(out,n)) return set_eax(c,11);
    uint8_t caps[48]{};
    caps[5]=1;
    std::memcpy(caps+8,device->name,std::strlen(device->name));
    caps[40]=2; // AUXCAPS_AUXIN
    caps[44]=1; // AUXCAPS_VOLUME
    std::memcpy(g_mem+out,caps,n);
    set_eax(c,0);
}
void aux_get(X86 *c) {
    auto *device=aux_device(arg(c,0));
    if (!device) return set_eax(c,2);
    const auto out=arg(c,1);
    if (!valid(out,4)) return set_eax(c,11);
    wr32(out,device->level->amplitude*0x10001u);
    set_eax(c,0);
}
void aux_set(X86 *c) {
    auto *device=aux_device(arg(c,0));
    if (!device) return set_eax(c,2);
    device->level->amplitude=arg(c,1)&0xffffu;
    apply_levels();
    set_eax(c,0);
}
void count(X86 *c) { set_eax(c,1); }
void open(X86 *c) {
    auto out=arg(c,0), id=arg(c,1), flags=arg(c,4);
    if (!valid(out,4)) return set_eax(c,11);
    if ((flags&0x0fffffff) || (flags>>28)==8) return set_eax(c,10);
    if (!flags && id) return set_eax(c,2);
    if (auto err=object(id,flags)) return set_eax(c,err);
    while (!next_handle || handles.count(next_handle)) ++next_handle;
    auto h=next_handle++;
    handles.emplace(h,true);
    wr32(out,h);
    set_eax(c,0);
}
void close(X86 *c) { set_eax(c,handles.erase(arg(c,0))?0:5); }

uint32_t request(X86 *c,uint32_t size,uint32_t max_query) {
    auto flags=arg(c,2), p=arg(c,1);
    if (auto err=object(arg(c,0),flags)) return err;
    if ((flags&0x0fffffff)>max_query) return 10;
    if (!valid(p,size) || rd32(p)!=size) return 11;
    return 0;
}
template<size_t N> void label(uint32_t p,const char (&text)[N]) {
    static_assert(N<=32);
    for (size_t i=0;i<N;i++) wr8(p+i,text[i]);
}
void line_info(X86 *c) {
    if (auto err=request(c,168,4)) return set_eax(c,err);
    auto p=arg(c,1);
    bool src=false;
    switch (arg(c,2)&15) {
    case 0:
        if (rd32(p+4)) return set_eax(c,1024);
        break;
    case 1:
        if (rd32(p+4) || rd32(p+8)) return set_eax(c,1024);
        src=true;
        break;
    case 2:
        src=rd32(p+12)==source;
        if (!src && rd32(p+12)!=destination) return set_eax(c,1024);
        break;
    case 3:
        src=rd32(p+24)==0x1008;
        if (!src && rd32(p+24)!=4) return set_eax(c,1024);
        break;
    case 4:
        if (rd32(p+120)!=1 || rd32(p+124)) return set_eax(c,1024);
        src=true;
        break;
    }
    std::fill_n(g_mem+p+4,164,0);
    wr32(p+8,src?0:UINT32_MAX);
    wr32(p+12,src?source:destination);
    wr32(p+16,(src?0x80000000u:0u)|(!src || !waves.empty()?1u:0u));
    wr32(p+24,src?0x1008:4);
    wr32(p+28,2);wr32(p+32,src?0:1);wr32(p+36,2);
    if (src) {
        label(p+40,"Wave");label(p+56,"PCM playback");
        wr32(p+120,1);wr32(p+132,0x100);
        label(p+136,"ReMaple PCM");
    } else {
        label(p+40,"Speakers");label(p+56,"PCM output");
        wr32(p+124,UINT32_MAX);
    }
    set_eax(c,0);
}
void control(uint32_t p,uint32_t id) {
    bool toggle=(id%2)==0;
    std::fill_n(g_mem+p,148,0);
    wr32(p,148);wr32(p+4,id);wr32(p+8,toggle?mute:volume);
    wr32(p+12,1); // MIXERCONTROL_CONTROLF_UNIFORM
    if (toggle) {label(p+20,"Mute");label(p+36,"Mute");}
    else {label(p+20,"Volume");label(p+36,"Volume");}
    wr32(p+104,toggle?1:65535);
    wr32(p+124,toggle?2:65536);
}
void controls(X86 *c) {
    if (auto err=request(c,24,2)) return set_eax(c,err);
    auto p=arg(c,1), query=arg(c,2)&15, line=rd32(p+4), key=rd32(p+8);
    auto n=rd32(p+12), out=rd32(p+20);
    if (n!=(query?1u:2u) || rd32(p+16)!=148 || !valid(out,n*148)) return set_eax(c,11);
    if (query==1) {
        if (key<1 || key>4) return set_eax(c,1025);
        wr32(p+4,key<=2?destination:source);
        control(out,key);
    } else {
        if (line!=destination && line!=source) return set_eax(c,1024);
        unsigned first=line==destination?1:3;
        if (!query) {control(out,first);control(out+148,first+1);}
        else {
            if (key!=volume && key!=mute) return set_eax(c,1025);
            control(out,first+(key==mute));
        }
    }
    set_eax(c,0);
}
void details(X86 *c,bool setting) {
    if (auto err=request(c,24,0)) return set_eax(c,err);
    auto p=arg(c,1), id=rd32(p+4), ptr=rd32(p+20);
    if (id<1 || id>4) return set_eax(c,1025);
    if (rd32(p+8)!=1 || rd32(p+12) || rd32(p+16)!=4 || !valid(ptr,4))
        return set_eax(c,11);
    auto &level=levels[(id-1)/2];
    bool toggle=id%2==0;
    if (setting) {
        auto value=rd32(ptr);
        if (value>(toggle?1u:65535u)) return set_eax(c,1026);
        if (toggle) level.muted=value!=0;
        else level.amplitude=value;
        apply_levels();
    } else wr32(ptr,toggle?uint32_t(level.muted):level.amplitude);
    set_eax(c,0);
}
void get_details(X86 *c) { details(c,false); }
void set_details(X86 *c) { details(c,true); }
// The PCM output is not an MCI driver. Enumerate an empty installed/open
// device set without publishing waveOut handles or posting notifications.
void mci_command(X86 *c) {
    const auto device=arg(c,0), command=arg(c,1), flags=arg(c,2), params=arg(c,3);
    constexpr uint32_t notify=1, wait=2, quantity=0x100, opened=0x200, name=0x400;
    constexpr uint32_t invalid_id=257, no_driver=266, overflow=268, missing=273,
        unsupported=274, out_of_range=282, incompatible=284, null_block=297;
    if (flags&notify) return set_eax(c,unsupported);
    switch (command) {
    case 0x803: // MCI_OPEN
        return set_eax(c,no_driver);
    case 0x804: // MCI_CLOSE
        if (flags&~wait) return set_eax(c,unsupported);
        return set_eax(c,device==UINT32_MAX?0:invalid_id);
    case 0x810: { // MCI_SYSINFO_PARMSA on i686
        if (!valid(params,20)) return set_eax(c,null_block);
        if (flags&~(wait|quantity|opened|name)) return set_eax(c,unsupported);
        const auto query=flags&(quantity|name);
        if (!query) return set_eax(c,missing);
        if (query==(quantity|name)) return set_eax(c,incompatible);
        if (query==name) return set_eax(c,out_of_range);
        const auto out=rd32(params+4), capacity=rd32(params+8);
        if (capacity<4) return set_eax(c,overflow);
        if (!valid(out,4)) return set_eax(c,null_block);
        wr32(out,0);
        return set_eax(c,0);
    }
    default:
        return set_eax(c,invalid_id);
    }
}
constexpr ImportShim routes[]={
    {"WINMM.dll","auxGetNumDevs",0,aux_count},
    {"WINMM.dll","auxGetDevCapsA",3,aux_caps},
    {"WINMM.dll","auxGetVolume",2,aux_get},
    {"WINMM.dll","auxSetVolume",2,aux_set},
    {"WINMM.dll","mciSendCommandA",4,mci_command},
    {"WINMM.dll","mixerOpen",5,open},
    {"WINMM.dll","mixerClose",1,close},
    {"WINMM.dll","mixerGetNumDevs",0,count},
    {"WINMM.dll","mixerGetLineInfoA",3,line_info},
    {"WINMM.dll","mixerGetLineControlsA",3,controls},
    {"WINMM.dll","mixerGetControlDetailsA",3,get_details},
    {"WINMM.dll","mixerSetControlDetails",3,set_details},
};
}
