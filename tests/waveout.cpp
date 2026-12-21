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
static int applied=123;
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
    applied=p->volume;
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
void host_audio_set_volume(int32_t channel,int32_t v){
    assert(allocated && channel==1);
    applied=v;
}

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
    for(const auto &entry:absent_devices){
        assert(slots.emplace(key_of(entry.dll,entry.name),entries.size()).second);
        entries.push_back({entry.fn,entry.argc_stdcall});
    }
    install_mix();
    unsigned count=0;
    auto routes=v083_pcm_routes(count);
    assert(count==12);
    for(unsigned i=0;i<count;i++){
        auto &entry=routes[i];
        auto key=key_of(entry.dll,entry.name);
        auto &slot=entries.at(slots.at(key));
        assert(slot.fn==entry.fn && slot.argc==entry.argc_stdcall);
        assert(registry().at(key).fn==entry.fn);
        registered.at(entry.name)=registry().at(key);
    }
    {
        constexpr uint32_t block=256, out=321;
        auto command=[](uint32_t id,uint32_t op,uint32_t flags,uint32_t p){
            return call("mciSendCommandA",{id,op,flags,p});
        };
        memset(g_mem+block,0,20);
        wr32(block+4,out);wr32(block+8,4);wr32(block+12,1);
        for (unsigned flags:{0x100u,0x302u}) {
            memset(g_mem+out-1,0xcc,6);
            assert(!command(0,0x810,flags,block));
            assert(!rd32(out)&&rd8(out-1)==0xcc&&rd8(out+4)==0xcc);
            assert(rd32(block+4)==out&&rd32(block+8)==4);
        }
        wr32(out,0x11223344);
        assert(command(0,0x810,0x100,0)==297);
        assert(command(0,0x810,0x100,0xfffffff0)==297);
        assert(command(0,0x810,0x101,block)==274);
        assert(command(0,0x810,0x500,block)==284);
        assert(command(0,0x810,0x400,block)==282);
        assert(command(0,0x810,0x200,block)==273);
        wr32(block+8,3);
        assert(command(0,0x810,0x100,block)==268);
        wr32(block+8,4);wr32(block+4,0xfffffffe);
        assert(command(0,0x810,0x100,block)==297);
        assert(command(0,0x803,0,block)==266);
        assert(command(1,0x814,0,block)==257);
        assert(command(1,0x804,0,0)==257);
        assert(!command(~0u,0x804,2,0));
        assert(rd32(out)==0x11223344);
    }
    assert(call("waveInGetDevCapsA",{0,64,48})==2);
    assert(call("auxGetNumDevs",{})==1);
    memset(g_mem+63,0xcc,50);
    assert(call("auxGetDevCapsA",{1,64,48})==2 && rd8(64)==0xcc);
    assert(call("auxGetDevCapsA",{0,GUEST_SIZE-47,48})==11);
    assert(!call("auxGetDevCapsA",{~0u,64,8}) && rd8(72)==0xcc);
    assert(!call("auxGetDevCapsA",{0,64,96}) && rd8(63)==0xcc && rd8(112)==0xcc);
    assert(!strcmp((char*)g_mem+72,"ReMaple PCM Source") && rd16(104)==2 && rd32(108)==1);
    assert(call("auxSetVolume",{1,0})==2 && call("auxGetVolume",{1,64})==2);
    assert(call("auxGetVolume",{0,GUEST_SIZE-3})==11 && call("auxGetVolume",{0,0})==11);
    assert(!call("auxGetVolume",{0,64}) && rd32(64)==~0u);
    wr32(64,0x12345678);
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

constexpr unsigned line=2048,request=2304,records=2400,value=2800,handle_flag=0x80000000;
static unsigned control(unsigned h,unsigned id,unsigned x,bool set=true){
    for(auto i:{0,4,8,12,16,20})wr32(request+i,0);
    wr32(request,24);wr32(request+4,id);wr32(request+8,1);
    wr32(request+16,4);wr32(request+20,value);
    wr32(value,x);wr32(value+4,0xdead);
    auto status=call(set?"mixerSetControlDetails":"mixerGetControlDetailsA",{h,request,handle_flag});
    assert(rd32(value+4)==0xdead);
    return status;
}
static unsigned mixer_test(unsigned wave){
    assert(call("mixerGetNumDevs",{})==1);
    assert(call("mixerOpen",{GUEST_SIZE-3,0,0,0,0})==11);
    assert(call("mixerOpen",{64,1,0,0,0})==2);
    assert(call("mixerOpen",{64,0,0,0,0x30000})==10);
    assert(call("mixerOpen",{64,0,0,0,0x90000000})==5);
    assert(!call("mixerOpen",{64,wave,0,0,0x90000000}));
    auto h=rd32(64);
    assert(!call("mixerOpen",{64,0,0,0,0}));
    auto other=rd32(64);
    assert(h && other && h!=other);
    auto info=[&](unsigned query){return call("mixerGetLineInfoA",{h,line,handle_flag|query});};
    wr32(line,167);
    assert(info(0)==11);
    wr32(line,168);wr32(line+168,123);
    assert(!info(0) && rd32(line+24)==4 && rd32(line+32)==1 && rd32(line+36)==2);
    auto dest=rd32(line+12);
    wr32(line+8,1);assert(info(1)==1024);
    wr32(line+8,0);
    assert(!info(1) && rd32(line+24)==0x1008 && rd32(line+120)==1 && rd32(line+168)==123);
    auto src=rd32(line+12);
    assert(src!=dest && !info(2) && !info(3) && !info(4));
    wr32(line+24,123);assert(info(3)==1024);
    wr32(line+12,dest);assert(!info(2));
    auto query=[&](unsigned flags){return call("mixerGetLineControlsA",{h,request,handle_flag|flags});};
    wr32(request,24);wr32(request+4,dest);wr32(request+12,2);
    wr32(request+16,148);wr32(request+20,GUEST_SIZE-295);
    assert(query(0)==11);
    wr32(request+20,records);wr32(records+296,456);
    assert(!query(0) && rd32(records+296)==456 && rd32(records+4)==1);
    assert(rd32(records+8)==0x50030001 && rd32(records+104)==65535);
    assert(rd32(records+148+8)==0x20010002 && rd32(records+148+104)==1);
    wr32(request+12,1);wr32(request+8,3);
    assert(!query(1) && rd32(request+4)==src && rd32(records+4)==3);
    wr32(request+8,0x20010002);assert(!query(2) && rd32(records+4)==4);
    wr32(request+8,42);assert(query(2)==1025);
    assert(control(h,5,0)==1025 && control(h,2,2)==1026);
    assert(!control(h,1,32768) && !control(other,1,0,false) && rd32(value)==32768);
    assert(control(other,1,65536)==1026 && applied==123);
    wr32(request+8,2);assert(call("mixerSetControlDetails",{h,request,handle_flag})==11);
    assert(!call("mixerClose",{other}) && call("mixerClose",{other})==5);
    assert(control(other,1,0)==5);
    return h;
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
    auto mixer=mixer_test(h);
    wr32(hdr,pcm);wr32(hdr+4,4);wr32(pcm,0x04030201);
    assert(call("waveOutWrite",{h,hdr,32})==34);
    assert(call("waveOutPrepareHeader",{h,hdr,31})==11);
    assert(call("waveOutPrepareHeader",{h,hdr,32})==0 && rd32(hdr+16)==2);
    assert(call("waveOutWrite",{h,hdr,32})==0 && rd32(hdr+16)==18);
    assert(samples==std::vector<uint8_t>({1,2,3,4}) && applied==-602);
    assert(!call("auxSetVolume",{0,0x12348000}) && applied==-1204);
    assert(!control(mixer,3,0,false) && rd32(value)==32768);
    assert(!call("auxSetVolume",{~0u,0}) && applied==-10000);
    assert(!control(mixer,3,32768) && applied==-1204);
    assert(!call("auxGetVolume",{~0u,80}) && rd32(80)==0x80008000);
    assert(!control(mixer,4,1) && applied==-10000);
    assert(!call("waveOutSetVolume",{h,0x80008000}) && applied==-10000);
    assert(!control(mixer,4,0) && applied==-1806);
    assert(!control(mixer,2,1) && applied==-10000);
    assert(!control(mixer,2,0) && applied==-1806);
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
    assert(!control(mixer,3,0,false) && rd32(value)==32768);
    waveout_shutdown();
    assert(!call("auxGetVolume",{0,80}) && rd32(80)==~0u);
    assert(call("mixerClose",{mixer})==5);
    assert(!call("mixerOpen",{64,0,0,0,0}));
    assert(!control(rd32(64),1,0,false) && rd32(value)==65535);
    assert(!call("mixerClose",{rd32(64)}));
    std::cout<<"waveOut PCM lifecycle OK\n";
}
