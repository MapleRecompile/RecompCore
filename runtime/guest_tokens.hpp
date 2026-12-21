#pragma once
#include <cstdint>
#include <map>
#include <mutex>

// Empty guest tokens only. No host identity, privileges or OS handles.
namespace recompcore::tokens {
using U=uint32_t;
struct Table {
    std::mutex lock;
    std::map<U,U> rights;
    U next=0x59000000;

    void reset(){
        std::lock_guard guard(lock);
        rights.clear();
        next=0x59000000;
    }
    bool close(U id){
        std::lock_guard guard(lock);
        return rights.erase(id)!=0;
    }
    U create(U access,U out){
        if(!out||!gm_valid(out,4))return 998;
        if(access&~0x28u)return 5;
        std::lock_guard guard(lock);
        if(next>=0x5a000000||rights.size()>=4096)return 8;
        rights.emplace(next,access);
        wr32(out,next++);
        return 0;
    }
    U adjust(U id,U disable,U state,U size,U previous,U needed){
        std::lock_guard guard(lock);
        const auto it=rights.find(id);
        if(it==rights.end())return 6;
        const U required=previous?0x28:0x20;
        if((it->second&required)!=required)return 5;
        U count=0;
        if(!disable){
            if(!state||!gm_valid(state,4))return 998;
            count=rd32(state);
            if(count>(UINT32_MAX-4)/12||!gm_valid(state,4+12*count))return 998;
        }
        if(previous){
            if(!needed||!gm_valid(needed,4))return 998;
            wr32(needed,4);
            if(size<4)return 122;
            if(!gm_valid(previous,4))return 998;
            wr32(previous,0);
        }
        return count?1300:0;
    }
};
}
static recompcore::tokens::Table guest_tokens;
