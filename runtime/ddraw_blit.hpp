#pragma once
#include "guest_ddraw.hpp"
#include <algorithm>
#include <utility>
#include <array>
#include <vector>

namespace guest_ddraw {
// Keep lockable surfaces authoritative in CPU memory. Only the final image
// goes to the GPU, so a following Lock never waits on an asynchronous readback.
template<class Memory> struct Blitter {
    Surfaces<Memory>& pool;
    using Palette = std::array<uint16_t,256>;
    uint8_t *row(const Surface& s,U y){
        return pool.mem.ptr(s.pixels+y*s.pitch,s.pitch);
    }
    U fill(U id,Rect r,U color){
        auto s=pool.get(id);
        if(!s||!s->contains(r))return invalid;
        if(s->locked)return busy;
        U n=U(s->format);
        for(U y=r.y;y<r.bottom;++y){
            auto p=row(*s,y);
            for(U x=r.x;x<r.right;++x)std::memcpy(p+x*n,&color,n);
        }
        return 0;
    }
    U copy(U dst,int dx,int dy,U src,Rect r,int key=-1,const Palette *palette=nullptr){
        auto s=pool.get(src),d=pool.get(dst);
        if(!s||!d||!s->contains(r))return invalid;
        if(s->locked||d->locked)return busy;
        if(s->format!=d->format&&!(palette&&s->format==Format::index8&&d->format==Format::rgb565))
            return unsupported;
        const U sn=U(s->format),dn=U(d->format);
        const int64_t left=std::max<int64_t>(0,dx),top=std::max<int64_t>(0,dy);
        const int64_t right=std::min<int64_t>(d->width,int64_t(dx)+r.right-r.x);
        const int64_t bottom=std::min<int64_t>(d->height,int64_t(dy)+r.bottom-r.y);
        if(left>=right||top>=bottom)return 0;
        // A same-surface blit may overlap in either direction.
        const bool reverse=dst==src&&dy>int64_t(r.y);
        std::vector<uint8_t> temp(dst==src?(right-left)*sn:0);
        for(auto i=top;i<bottom;++i){
            auto y=reverse?bottom-1-(i-top):i;
            auto from=row(*s,U(r.y+y-dy))+(r.x+left-dx)*sn;
            auto to=row(*d,U(y))+left*dn;
            if(dst==src){
                std::memcpy(temp.data(),from,temp.size());
                from=temp.data();
            }
            for(auto x=left;x<right;++x,from+=sn,to+=dn){
                int v=0;
                std::memcpy(&v,from,sn);
                if(v==key)continue;
                if(sn!=dn)v=(*palette)[v];
                std::memcpy(to,&v,dn);
            }
        }
        return 0;
    }
    U flip(U front,U back){
        auto a=pool.get(front),b=pool.get(back);
        if(!a||!b||a==b||a->format!=b->format||a->width!=b->width||a->height!=b->height)return invalid;
        if(a->locked||b->locked)return busy;
        std::swap(a->pixels,b->pixels);
        return 0;
    }
};
}
