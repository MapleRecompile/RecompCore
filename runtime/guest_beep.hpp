#pragma once
#include "dx/host_api.h"
#include <array>

// The kit allocates DirectSound and waveOut channels from this same pool.
int32_t dx_alloc_audio_channel();
void dx_free_audio_channel(int32_t);

namespace guest_beep {
inline bool (*submit)(uint32_t)=nullptr;
inline int32_t channel=-1;

// Original short triangle tones with a linear attack and release. The host
// copies the samples during submission, so no guest pointer outlives the call.
inline bool play(uint32_t type) {
    const unsigned hz = type==0x10 ? 330 : type==0x20 ? 660 : type==0x30 ? 440 :
                        type==0x40 ? 880 : 550;
    if (channel<0) channel=dx_alloc_audio_channel();
    if (channel<0) return false;
    std::array<int16_t,2400> pcm{};
    for (unsigned i=0;i<pcm.size();++i) {
        int phase=int(i*hz%24000);
        int sample=(phase<12000 ? phase : 24000-phase)-6000;
        int envelope=i<120 ? int(i)*19 : int(pcm.size()-1-i);
        pcm[i]=int16_t(sample*envelope/2280);
    }
    HostAudioPlay request{};
    request.channel=channel;
    request.pcm=pcm.data();
    request.bytes=sizeof(pcm);
    request.sample_rate=24000;
    request.channels=1;
    request.bits=16;
    host_audio_play(&request);
    return true;
}

inline void close() {
    submit=nullptr;
    if (channel<0) return;
    host_audio_stop(channel);
    dx_free_audio_channel(channel);
    channel=-1;
}
}
