// Render the same PCM as the UI shim through the offline consumer mixer.
#include "beep-host.inc"
#include "guest_beep.hpp"

static bool reserved;
int32_t dx_alloc_audio_channel(){assert(!reserved);reserved=true;return 7;}
void dx_free_audio_channel(int32_t ch){assert(ch==7&&reserved);reserved=false;}

static void frames(unsigned count){
    left.clear();right.clear();
    float peak=0;
    assert(host_audio_offline_render(count,&peak)==count);
    assert(left.size()==count&&left==right);
    assert(peak<1.f);
}

int main(){
    assert(host_audio_offline_begin(48000,4096));
    for(unsigned type:{0,16,32,48,64}){
        assert(guest_beep::play(type));
        frames(4096);
        assert(*std::max_element(left.begin(),left.end())>.05f);
        assert(*std::min_element(left.begin(),left.end())<-.05f);
        frames(704);
        frames(512);
        for(float sample:left)assert(std::fabs(sample)<1.e-6f);
    }
    assert(guest_beep::play(0x40));
    frames(100);
    guest_beep::close();
    assert(!reserved);
    frames(1024);
    for(float sample:left)assert(std::fabs(sample)<1.e-6f);
    assert(!host_audio_clipped_samples());
    host_audio_offline_end();
}
