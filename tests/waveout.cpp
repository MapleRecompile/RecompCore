// Pinned guest shims and memory accessors, with an explicitly stepped audio clock.
#include "wave-device.inc"
#include <cassert>
#include <iostream>
#include <set>
#include <algorithm>
#include <cstring>

alignas(16) static uint8_t arena[16384];
uint8_t *g_mem=arena;
uint32_t g_watch_len,g_watch_base,g_dirty_count;
RecompDirty g_dirty[RECOMP_DIRTY_SLOTS];
void recomp_watch_hit(uint32_t,uint32_t,uint64_t){assert(false);}
int log_level(){return 0;}
bool log_once(const char*,const char*,...){return true;}
void log_msg(int,const char*,...){assert(false);}

static bool allocated;
static uint32_t played;
static std::vector<uint8_t> samples;
int32_t dx_alloc_audio_channel(){
    if(allocated)return -1;
    allocated=true;
    return 1;
}
void dx_free_audio_channel(int32_t ch){assert(ch==1 && allocated);allocated=false;}
void host_audio_stop(int32_t ch){assert(ch==1);played=0;samples.clear();}
void host_audio_play(const HostAudioPlay *p){
    assert(p->sample_rate==8000 && p->bits==8 && p->channels==1 && p->channel==1);
    auto ptr=static_cast<const uint8_t*>(p->pcm);
    samples.assign(ptr,ptr+p->bytes);
}
int32_t host_audio_stream(int32_t ch){assert(ch==1);return 0;}
uint32_t host_audio_played_bytes(int32_t){return played;}
uint32_t host_audio_queued_bytes(int32_t){return samples.size()-played;}
int32_t host_audio_queue(int32_t,const void *data,uint32_t n){
    auto p=static_cast<const uint8_t*>(data);
    samples.insert(samples.end(),p,p+n);
    return n;
}
void host_audio_set_volume(int32_t,int32_t){assert(false);}

static std::map<std::string,ImportShim> registered;
void imports_register(const ImportShim *rows,size_t n){
    for(size_t i=0;i<n;++i)
        if(std::string(rows[i].dll)=="WINMM.dll"){
            auto inserted=registered.emplace(rows[i].name,rows[i]);
            assert(inserted.second);
        }
}
static X86 cpu{};
static uint32_t call(const char *name,std::initializer_list<uint32_t> args){
    const auto &row=registered.at(name);
    assert(row.fn && row.argc_stdcall==args.size());
    cpu.r[R_ESP]=1024;
    wr32(1024,0x401000);
    uint32_t p=1028;
    for(auto x:args){wr32(p,x);p+=4;}
    cpu.r[R_EAX]=0xcccccccc;
    for(unsigned i=1;i<8;i++) if(i!=R_ESP) cpu.r[i]=0xfeed0000u+i;
    row.fn(&cpu);
    for(unsigned i=1;i<8;i++) if(i!=R_ESP) assert(cpu.r[i]==0xfeed0000u+i);
    p=1028;
    for(auto x:args){assert(rd32(p)==x);p+=4;}
    assert(cpu.r[R_ESP]==1024 && rd32(1024)==0x401000);
    return cpu.r[R_EAX];
}

namespace binding {
struct Tramp { void (*fn)(X86*); unsigned argc; };
static std::map<std::string,unsigned> slots;
static std::vector<Tramp> entries;
static auto& index(){return slots;}
static auto& tramps(){return entries;}
static void free_slot_update(unsigned i,const std::string&){assert(i<entries.size());}
static void leaf_slot_update(unsigned i){assert(i<entries.size());}
#include "winmm-bodies.inc"

void check(){
    binding::imports_register(&legacy,1);
    const auto mixer=key_of("WINMM.dll","mixerOpen");
    assert(registry().at(mixer).argc_stdcall==6);
    slots[mixer]=0;
    entries.push_back({legacy.fn,legacy.argc_stdcall});
    // A late registration must also update each already-resolved null slot.
    for(const auto &stub:legacy_devices){
        assert(!stub.fn);
        binding::imports_register(&stub,1);
        const auto key=key_of(stub.dll,stub.name);
        assert(slots.emplace(key,entries.size()).second);
        entries.push_back({nullptr,stub.argc_stdcall});
    }
    install();
    assert(entries[0].argc==5 && entries[0].fn==mixer_no_driver);
    assert(registry().size()==std::size(winmm_devices));
    for(const auto &row:winmm_devices){
        const auto key=key_of("WINMM.dll",row.name);
        const auto &bound=registry().at(key);
        assert(bound.fn==row.fn && bound.argc_stdcall==row.argc_stdcall);
        const auto &tramp=entries.at(slots.at(key));
        assert(tramp.fn==bound.fn && tramp.argc==bound.argc_stdcall);
        assert(registered.emplace(row.name,bound).second);
    }
    binding::imports_register(absent_devices,std::size(absent_devices));
    for(const auto &entry:absent_devices)
        assert(registered.emplace(entry.name,registry().at(key_of(entry.dll,entry.name))).second);
    assert(!call("auxGetNumDevs",{}) && !call("mixerGetNumDevs",{}));
    for(auto h:{0u,1u,~0u}){
        memset(g_mem+64,0xcc,48);
        assert(call("mixerOpen",{64,h,12,34,0x30000})==6);
        assert(call("mixerClose",{h})==6);
        for(auto api:{"mixerGetControlDetailsA","mixerGetLineControlsA","mixerGetLineInfoA","mixerSetControlDetails"})
            assert(call(api,{h,64,0})==6);
        assert(call("mciSendCommandA",{h,0x803,0,64})==266);
        for(unsigned i=64;i<112;++i)assert(rd8(i)==0xcc);
    }
    wr32(64,0x12345678);
    assert(call("mixerOpen",{64,0,0,0,0})==6 && rd32(64)==0x12345678);
    for(auto name:{"auxGetDevCapsA","waveInGetDevCapsA"}) assert(call(name,{0,64,48})==2);
    for(auto name:{"auxGetVolume","auxSetVolume"}) assert(call(name,{0,64})==2);
    assert(!call("waveInGetNumDevs",{}));
    for(auto name:{"waveInClose","waveInStart","waveInStop","waveInReset"}) assert(call(name,{42})==5);
    for(auto name:{"waveInPrepareHeader","waveInUnprepareHeader","waveInAddBuffer"})
        assert(call(name,{42,64,32})==5);
    assert(call("waveInOpen",{64,~0u,128,0,0,1})==6 && rd32(64)==0x12345678);
    assert(call("waveInOpen",{64,~0u,128,0,0,0})==6 && !rd32(64));
    assert(call("waveOutGetNumDevs",{})==1);
    assert(call("waveOutGetDevCapsA",{0,768,52})==0);
    const auto formats=rd32(808);
    unsigned bit=0;
    for(unsigned hz:{11025,22050,44100,48000,96000})
        for(unsigned bits:{8,16})for(unsigned channels:{1,2}){
            unsigned align=channels*bits/8;
            wr16(128,1);wr16(130,channels);wr32(132,hz);wr32(136,hz*align);
            wr16(140,align);wr16(142,bits);
            assert(formats&(1u<<bit++));
            assert(!call("waveOutOpen",{64,0,128,0,0,1}) && !allocated);
        }
    assert(formats==(1u<<bit)-1);
}
}

int main(){
    waveout_register();
    binding::check();
    constexpr uint32_t out=64, fmt=128, hdr=256, pcm=512;
    wr16(fmt,1);wr16(fmt+2,1);wr32(fmt+4,8000);wr32(fmt+8,8000);
    wr16(fmt+12,1);wr16(fmt+14,8);
    auto open=[&](uint32_t flags){return call("waveOutOpen",{out,~0u,fmt,0,0,flags});};
    assert(open(1)==0 && !rd32(out) && !allocated);
    assert(open(0x30000)==8 && !rd32(out));
    wr16(fmt+12,2);
    assert(open(0)==32 && !allocated);
    wr16(fmt+12,1);
    assert(open(0)==0 && allocated);
    auto h=rd32(out);
    assert(h && open(0)==4 && !rd32(out));
    wr32(76,123);wr32(80,99);wr32(84,456);
    assert(call("waveOutGetID",{h,0})==11 && call("waveOutGetID",{h,GUEST_SIZE-3})==11);
    assert(call("waveOutGetID",{0,80})==5 && rd32(80)==99);
    assert(!call("waveOutGetID",{h,80}) && !rd32(80) && rd32(76)==123 && rd32(84)==456);
    wr32(hdr,pcm);wr32(hdr+4,4);wr32(pcm,0x04030201);
    assert(call("waveOutWrite",{h,hdr,32})==34);
    assert(call("waveOutPrepareHeader",{h,hdr,31})==11);
    assert(call("waveOutPrepareHeader",{h,hdr,32})==0 && rd32(hdr+16)==2);
    assert(call("waveOutWrite",{h,hdr,32})==0 && rd32(hdr+16)==18);
    assert(samples==std::vector<uint8_t>({1,2,3,4}));
    assert(call("waveOutWrite",{h,hdr,32})==33);
    assert(call("waveOutUnprepareHeader",{h,hdr,32})==33);
    assert(call("waveOutClose",{h})==33);
    played=3;waveout_frame_pump(&cpu);assert(rd32(hdr+16)==18);
    played=4;waveout_frame_pump(&cpu);assert(rd32(hdr+16)==3);
    assert(call("waveOutWrite",{h,hdr,32})==0 && samples.size()==8);
    assert(call("waveOutReset",{h})==0 && rd32(hdr+16)==3 && samples.empty());
    assert(call("waveOutUnprepareHeader",{h,hdr,32})==0 && rd32(hdr+16)==1);
    assert(call("waveOutClose",{h})==0 && !allocated);
    wr32(80,98);
    assert(call("waveOutGetID",{h,80})==5 && rd32(80)==98);
    assert(call("waveOutClose",{h})==5);
    assert(call("waveOutReset",{h})==5);
    std::cout<<"waveOut PCM lifecycle OK\n";
}
