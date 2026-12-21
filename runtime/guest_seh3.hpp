#pragma once
#include <cstdlib>

// i386 MSVC SEH3. Only trivial locals may span guest calls since the
// dispatcher can transfer control directly to a saved host checkpoint.
namespace guest_filters {
namespace seh3_detail {
constexpr uint32_t end = UINT32_MAX;

inline bool stack(X86 *c, uint32_t address, uint32_t size) {
    const auto teb = c->fs_base;
    return teb && gm_valid(teb,12) && address && gm_valid(address,size)
        && address >= rd32(teb+8) && address+size <= rd32(teb+4);
}

struct Scope { uint32_t parent, filter, action; };

inline bool read(uint32_t table, uint32_t level, Scope &out) {
    if (!table || level >= 4096 || table > UINT32_MAX-12*level) return false;
    const auto entry = table+12*level;
    if (!gm_valid(entry,12)) return false;
    out = {rd32(entry), rd32(entry+4), rd32(entry+8)};
    return (out.parent == end || out.parent < level)
        && (!out.filter || gm_valid(out.filter,1)) && out.action && gm_valid(out.action,1);
}

inline bool valid(uint32_t table, uint32_t level) {
    Scope item;
    while (level != end) {
        if (!read(table,level,item)) return false;
        level = item.parent;
    }
    return true;
}

inline uint32_t invoke(X86 *c, uint32_t fn, uint32_t frame) {
    const auto saved = c->r[R_EBP];
    c->r[R_EBP] = frame+16;
    const auto result = guest_call(c,fn,nullptr,0);
    c->r[R_EBP] = saved;
    return result;
}

inline void cleanup(X86 *c, uint32_t frame, uint32_t table, uint32_t stop) {
    Scope item;
    for (auto level=rd32(frame+12); level!=stop; level=item.parent) {
        if (!read(table,level,item)) std::abort();
        // Retire this level before a finally block can raise again.
        wr32(frame+12,item.parent);
        if (!item.filter) invoke(c,item.action,frame);
    }
}
}

static void seh3(X86 *c) {
    using namespace seh3_detail;
    const auto record=arg(c,0), frame=arg(c,1), context=arg(c,2), sp=c->r[R_ESP];
    if (!record || !gm_valid(record,80) || frame<8 || !stack(c,frame-8,24)) std::abort();
    const auto table=rd32(frame+8), first=rd32(frame+12);
    if (!valid(table,first)) std::abort();
    if (rd32(record+4)&6) {
        cleanup(c,frame,table,end);
        return set_eax(c,1);
    }
    if (sp<12 || !stack(c,sp-12,12) || sp>frame-8) std::abort();
    const auto previous=rd32(frame-4);
    wr32(sp-8,record);
    wr32(sp-4,context);
    wr32(frame-4,sp-8);
    c->r[R_ESP]=sp-8;
    uint32_t disposition=1;
    Scope item;
    for (auto level=first; level!=end; level=item.parent) {
        if (!read(table,level,item)) std::abort();
        if (!item.filter) continue;
        const auto result=int32_t(invoke(c,item.filter,frame));
        if (!result) continue;
        if (result<0) {
            disposition=0;
            break;
        }
        const auto target=rd32(frame-8);
        if (target<sp || target>frame || !stack(c,target,4)) std::abort();
        recomp_seh_unwind(c,frame,0,record,0);
        cleanup(c,frame,table,level);
        wr32(frame+12,item.parent);
        c->r[R_ESP]=target;
        c->r[R_EBP]=frame+16;
        recomp_seh_intercept(c,item.action);
        std::abort();
    }
    wr32(frame-4,previous);
    c->r[R_ESP]=sp;
    set_eax(c,disposition);
}
}
