#pragma once
#include <cstdint>
#include <cstring>
#include <limits>
#include <unordered_map>

// IDirectDrawSurface v1. Host supplies a guest vtable and an allocator with
// alloc(bytes), free(address) and ptr(address,bytes) for validated guest spans.
namespace guest_ddraw {
using U = std::uint32_t;
constexpr U invalid=0x80070057, unsupported=0x80004001, no_interface=0x80004002,
            busy=0x887601ae, not_locked=0x88760248;
enum class Format : U { index8=1, rgb565=2 };
struct Rect { U x,y,right,bottom; };
struct Surface {
    U pixels,width,height,pitch;
    Format format;
    U refs=1, locked=0;
    bool contains(Rect r) const {
        return r.x<r.right && r.y<r.bottom && r.right<=width && r.bottom<=height;
    }
};
template<class Memory> struct Surfaces {
    Memory &mem;
    std::unordered_map<U,Surface> items;
    explicit Surfaces(Memory &m):mem(m){}
    Surfaces(const Surfaces&)=delete;
    ~Surfaces(){ for(auto &[id,s]:items){mem.free(s.pixels);mem.free(id);} }
    Surface *get(U id){
        auto i=items.find(id);
        return i==items.end()?nullptr:&i->second;
    }
    U create(U table,U w,U h,Format fmt){
        if(!table||!w||!h||(fmt!=Format::rgb565&&fmt!=Format::index8))return 0;
        auto pitch=(uint64_t(w)*U(fmt)+3)&~uint64_t(3);
        if(pitch>INT32_MAX || pitch*h>UINT32_MAX)return 0;
        U id=mem.alloc(4);
        if(!id)return 0;
        U p=mem.alloc(U(pitch*h));
        if(!p){mem.free(id);return 0;}
        std::memcpy(mem.ptr(id,4),&table,4);
        std::memset(mem.ptr(p,U(pitch*h)),0,U(pitch*h));
        items.emplace(id,Surface{p,w,h,U(pitch),fmt});
        return id;
    }
    U addref(U id){auto s=get(id);return s?++s->refs:0;}
    U release(U id){
        auto s=get(id);
        if(!s||--s->refs==0){
            if(s){mem.free(s->pixels);mem.free(id);items.erase(id);}
            return 0;
        }
        return s->refs;
    }
    U query(U id,const U (&iid)[4],U &out){
        static constexpr U unknown[]={0,0,0xc0,0x46000000};
        static constexpr U surface[]={0x6c14db81,0x11cea733,0x200021a5,0x60e50baf};
        out=0;
        if(!get(id))return invalid;
        if(std::memcmp(iid,unknown,16)&&std::memcmp(iid,surface,16))return no_interface;
        addref(id);out=id;return 0;
    }
    // Caller validates the descriptor span. DWORD offsets follow 32-bit DDSURFACEDESC.
    U lock(U id,Rect r,U (&d)[27]){
        auto s=get(id);
        if(!s||d[0]!=108||!s->contains(r))return invalid;
        if(s->locked)return busy;
        std::memset(d,0,sizeof d);
        d[0]=108;d[1]=0x100e;d[2]=s->height;d[3]=s->width;d[4]=s->pitch;
        d[9]=s->locked=s->pixels+r.y*s->pitch+r.x*U(s->format);
        d[18]=32;d[21]=8*U(s->format);
        if(s->format==Format::rgb565){
            d[19]=0x40;d[22]=0xf800;d[23]=0x07e0;d[24]=0x001f;
        }else d[19]=0x60;
        return 0;
    }
    // The trampoline passes the v1 vtable slot and the guest argument words.
    U invoke(U slot,const U *a,U count){
        if(!count||!get(a[0]))return invalid;
        const U id=a[0];
        if(slot==1&&count==1)return addref(id);
        if(slot==2&&count==1)return release(id);
        if(slot==32&&count==2)return unlock(id,a[1]);
        if(slot==0&&count==3){
            auto src=mem.ptr(a[1],16), dst=mem.ptr(a[2],4);
            if(!src||!dst)return 0x80004003;
            U iid[4],out;
            std::memcpy(iid,src,16);
            U hr=query(id,iid,out);
            std::memcpy(dst,&out,4);
            return hr;
        }
        if(slot==25&&count==5){
            if(a[3]&~1u || a[4])return unsupported;
            auto dst=mem.ptr(a[2],108);
            if(!dst)return invalid;
            Rect r{0,0,get(id)->width,get(id)->height};
            if(a[1]){
                auto rect=mem.ptr(a[1],16);
                if(!rect)return invalid;
                std::memcpy(&r,rect,16);
            }
            U d[27];
            std::memcpy(d,dst,sizeof d);
            U hr=lock(id,r,d);
            if(!hr)std::memcpy(dst,d,sizeof d);
            return hr;
        }
        return unsupported;
    }
    U unlock(U id,U addr){
        auto s=get(id);
        if(!s)return invalid;
        if(!s->locked)return not_locked;
        if(addr&&addr!=s->locked)return invalid;
        s->locked=0;return 0;
    }
};
}
