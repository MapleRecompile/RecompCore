// Pinned guest shims and memory accessors, with an explicitly stepped audio clock.
#include "dx/waveout.cpp"
#include <cassert>
#include <iostream>

alignas(16) static uint8_t arena[16384];
uint8_t *g_mem=arena;
uint32_t g_watch_len,g_watch_base,g_dirty_count;
RecompDirty g_dirty[RECOMP_DIRTY_SLOTS];
void recomp_watch_hit(uint32_t,uint32_t,uint64_t){assert(false);}
int log_level(){return 0;}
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
    row.fn(&cpu);
    assert(cpu.r[R_ESP]==1024 && rd32(1024)==0x401000);
    return cpu.r[R_EAX];
}

int main(){
    waveout_register();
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
    assert(call("waveOutClose",{h})==5);
    assert(call("waveOutReset",{h})==5);
    std::cout<<"waveOut PCM lifecycle OK\n";
}
