#pragma once
#include <algorithm>
#include <cstring>

// Guest pointers are i686 words. The consumer provides the movable GlobalBlock
// table and clipboard ownership rules in the same translation unit.
namespace guest_ole {
constexpr uint32_t pointer_error=0x80004003, no_interface=0x80004002, invalid=0x80070057;
constexpr uint32_t no_memory=0x8007000e, bad_seek=0x80030001, bad_pointer=0x80030009;
constexpr uint32_t medium_full=0x80030070, lock_error=0x80030021;
inline bool valid(uint32_t addr,uint32_t n) { return addr && gm_valid(addr,n); }

inline void task_alloc(X86 *c) { set_eax(c,heap_alloc(arg(c,0))); }
inline void task_free(X86 *c) {
    if (auto p=arg(c,0)) heap_free(p);
    set_eax(c,0);
}
inline void task_resize(X86 *c) {
    auto p=arg(c,0), n=arg(c,1);
    if (!p) set_eax(c,heap_alloc(n));
    else if (!n) task_free(c);
    else set_eax(c,heap_realloc(p,n));
}

struct Stream {
    uint32_t handle, position, refs=1;
};
inline std::unordered_map<uint32_t,Stream> streams;
inline uint32_t size(const GlobalBlock &b) { return b.address ? heap_size(b.address) : 0; }
inline uint32_t resize(GlobalBlock &b, uint32_t n) {
    if (n==size(b)) return 0;
    if (b.locks) return lock_error;
    if (!n) {
        if (b.address) heap_free(b.address);
        b.address=0;
        return 0;
    }
    auto p=heap_realloc(b.address,n,true);
    if (!p) return medium_full;
    b.address=p;
    return 0;
}
inline void put64(uint32_t p,uint32_t value) {
    if (p) { wr32(p,value); wr32(p+4,0); }
}

inline uint32_t make_stream(uint32_t handle,uint32_t pos);
inline bool supported(uint32_t iid) {
    const auto a=rd32(iid), b=rd32(iid+4), d=rd32(iid+8), e=rd32(iid+12);
    return ((a==0 || a==12) && b==0 && d==0xc0 && e==0x46000000) ||
           (a==0x0c733a30 && b==0x11ce2a1c && d==0xaa00e5ad && e==0x3d774400);
}

inline uint32_t transfer(Stream &s, GlobalBlock &b, bool write, uint32_t p, uint32_t n, uint32_t out) {
    if ((out && !valid(out,4)) || (n && !valid(p,n))) return bad_pointer;
    if (out) wr32(out,0);
    if (!n) return 0;
    const auto length=size(b);
    uint32_t count=n;
    if (write) {
        if (n>UINT32_MAX-s.position) return medium_full;
        if (s.position+n>length) {
            // A locked address must remain stable. Also reject a stale unlocked
            // source inside the allocation before reallocating it.
            if (b.address && p<b.address+length && b.address<p+n) return lock_error;
            if (auto err=resize(b,s.position+n)) return err;
        }
        std::memmove(g_mem+b.address+s.position,g_mem+p,n);
    } else {
        count=std::min(n,length-std::min(s.position,length));
        if (count) std::memmove(g_mem+p,g_mem+b.address+s.position,count);
    }
    s.position+=count;
    if (out) wr32(out,count);
    return count==n ? 0 : 1;
}

inline uint32_t copy_to(X86 *c, Stream &s, GlobalBlock &b) {
    const auto dest=arg(c,1), read=arg(c,4), written=arg(c,5);
    if ((read && !valid(read,8)) || (written && !valid(written,8))) return bad_pointer;
    put64(read,0); put64(written,0);
    auto it=streams.find(dest);
    if (it==streams.end()) return dest ? 0x80004001u : pointer_error;
    const auto remaining=size(b)-std::min(size(b),s.position);
    const auto n=arg(c,3) ? remaining : std::min(remaining,arg(c,2));
    if (!n) return 0;
    auto &target=it->second;
    auto &to=blocks.at(target.handle);
    if (n>UINT32_MAX-target.position) return medium_full;
    if (target.position+n>size(to))
        if (auto err=resize(to,target.position+n)) return err;
    std::memmove(g_mem+to.address+target.position,g_mem+b.address+s.position,n);
    s.position+=n;
    if (&target!=&s) target.position+=n;
    put64(read,n); put64(written,n);
    return 0;
}

template<unsigned Slot>
void method(X86 *c) {
    const auto self=arg(c,0);
    auto it=streams.find(self);
    if (it==streams.end()) return set_eax(c,Slot==1 || Slot==2 ? 0 : pointer_error);
    auto &s=it->second;
    auto &b=blocks.at(s.handle);
    if constexpr (Slot==0) {
        const auto iid=arg(c,1), out=arg(c,2);
        if (!valid(out,4)) return set_eax(c,pointer_error);
        wr32(out,0);
        if (!valid(iid,16)) return set_eax(c,pointer_error);
        if (!supported(iid)) return set_eax(c,no_interface);
        wr32(out,self);
        ++s.refs;
    } else if constexpr (Slot==1) {
        return set_eax(c,++s.refs);
    } else if constexpr (Slot==2) {
        if (--s.refs) return set_eax(c,s.refs);
        if (!--b.streams && b.delete_on_release) release_block(s.handle);
        streams.erase(it);
        heap_free(self);
    } else if constexpr (Slot==3 || Slot==4) {
        return set_eax(c,transfer(s,b,Slot==4,arg(c,1),arg(c,2),arg(c,3)));
    } else if constexpr (Slot==5) {
        const auto origin=arg(c,3), out=arg(c,4);
        if (out && !valid(out,8)) return set_eax(c,bad_pointer);
        const uint32_t base=origin==0 ? 0 : origin==1 ? s.position : size(b);
        const auto delta=int64_t(int32_t(arg(c,2)))*0x100000000LL+arg(c,1);
        if (origin>2 || delta < -int64_t(base) || delta>int64_t(UINT32_MAX-base))
            return set_eax(c,bad_seek);
        s.position=uint32_t(base+delta);
        put64(out,s.position);
    } else if constexpr (Slot==6) {
        return set_eax(c,arg(c,2) ? medium_full : resize(b,arg(c,1)));
    } else if constexpr (Slot==7) {
        return set_eax(c,copy_to(c,s,b));
    } else if constexpr (Slot==10 || Slot==11) {
        return set_eax(c,bad_seek); // No region locking.
    } else if constexpr (Slot==12) {
        const auto out=arg(c,1);
        if (!valid(out,72)) return set_eax(c,bad_pointer);
        std::memset(g_mem+out,0,72);
        wr32(out+4,2); // STGTY_STREAM
        wr32(out+8,size(b));
        wr32(out+40,2); // STGM_READWRITE
    } else if constexpr (Slot==13) {
        const auto out=arg(c,1);
        if (!valid(out,4)) return set_eax(c,pointer_error);
        auto clone=make_stream(s.handle,s.position);
        wr32(out,clone);
        if (!clone) return set_eax(c,no_memory);
    }
    // Commit and Revert have no pending transaction on a direct stream.
    set_eax(c,0);
}

inline uint32_t make_stream(uint32_t handle,uint32_t pos) {
    struct Entry { const char *name; void (*fn)(X86*); uint8_t words; };
    static constexpr Entry table[]{
        {"HGlobalStream_QueryInterface",method<0>,3},{"HGlobalStream_AddRef",method<1>,1},
        {"HGlobalStream_Release",method<2>,1},{"HGlobalStream_Read",method<3>,4},
        {"HGlobalStream_Write",method<4>,4},{"HGlobalStream_Seek",method<5>,5},
        {"HGlobalStream_SetSize",method<6>,3},{"HGlobalStream_CopyTo",method<7>,6},
        {"HGlobalStream_Commit",method<8>,2},{"HGlobalStream_Revert",method<9>,1},
        {"HGlobalStream_LockRegion",method<10>,6},{"HGlobalStream_UnlockRegion",method<11>,6},
        {"HGlobalStream_Stat",method<12>,3},{"HGlobalStream_Clone",method<13>,2}
    };
    const auto self=heap_alloc(4+4*std::size(table),true);
    if (!self) return 0;
    wr32(self,self+4);
    unsigned slot=0;
    for (auto &entry:table) {
        auto pc=imports_alloc_trampoline("ole32.dll",entry.name,entry.fn,entry.words);
        if (!pc) { heap_free(self); return 0; }
        wr32(self+4+4*slot++,pc);
    }
    streams.emplace(self,Stream{handle,pos});
    ++blocks.at(handle).streams;
    return self;
}

inline void create(X86 *c) {
    auto handle=arg(c,0);
    const auto out=arg(c,2);
    if (!valid(out,4)) return set_eax(c,pointer_error);
    wr32(out,0);
    const bool fresh=!handle;
    if (fresh) {
        handle=next_handle++;
        blocks.emplace(handle,GlobalBlock{0});
    } else if (!blocks.contains(handle) || handle==clipboard_text || blocks.at(handle).streams) {
        return set_eax(c,invalid);
    }
    auto self=make_stream(handle,0);
    if (!self) {
        if (fresh) release_block(handle);
        return set_eax(c,no_memory);
    }
    blocks.at(handle).delete_on_release=arg(c,1)!=0;
    wr32(out,self);
    set_eax(c,0);
}

inline void global_handle(X86 *c) {
    auto it=streams.find(arg(c,0));
    auto out=arg(c,1);
    if (!valid(out,4)) return set_eax(c,pointer_error);
    wr32(out,it==streams.end()?0:it->second.handle);
    set_eax(c,it==streams.end()?invalid:0);
}

inline uint32_t slot(uint32_t object,unsigned n) {
    if (!valid(object,4)) return 0;
    auto table=rd32(object);
    return valid(table,4*(n+1)) ? rd32(table+4*n) : 0;
}
inline void run(X86 *c) {
    const uint32_t object=arg(c,0), query=slot(object,0);
    if (!query) return set_eax(c,pointer_error);
    const auto tmp=heap_alloc(20,true);
    if (!tmp) return set_eax(c,no_memory);
    struct Scratch { uint32_t p; ~Scratch() { heap_free(p); } } buffer{tmp};
    wr32(tmp,0x126); wr32(tmp+8,0xc0); wr32(tmp+12,0x46000000);
    auto result=guest_call(c,query,object,tmp,tmp+16);
    auto runnable=rd32(tmp+16);
    if (result==no_interface) result=0;
    else if (!(result&0x80000000u)) {
        auto start=slot(runnable,4), release=slot(runnable,2);
        result=start && release ? guest_call(c,start,runnable,0) : pointer_error;
        if (release) guest_call(c,release,runnable);
    }
    set_eax(c,result);
}
}
