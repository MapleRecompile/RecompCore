// Called under the guest scheduler baton. The two interfaces share identity
// and lifetime. Only the interface pointers and vtables live in guest memory.
namespace error_info {
constexpr uint32_t no_interface = 0x80004002u, bad_pointer = 0x80004003u;
struct Object {
    uint32_t refs = 1, context = 0;
    uint8_t guid[16]{};
    uint32_t text[3]{}; // source, description, help file
};
static std::map<uint32_t,Object> objects;
static std::map<uint32_t,uint32_t> slots;

uint32_t base(uint32_t p) {
    if (objects.count(p)) return p;
    return p >= 4 && objects.count(p - 4) ? p - 4 : 0;
}
uint32_t release(uint32_t key) {
    auto &object = objects.at(key);
    if (--object.refs) return object.refs;
    for (auto b : object.text) bstr_free(b);
    objects.erase(key);
    heap_free(key);
    return 0;
}
bool reference(uint32_t p, bool retain) {
    if (!p) return true;
    if (auto key = base(p)) {
        if (retain) ++objects.at(key).refs;
        else release(key);
        return true;
    }
    if (retain && (!valid(p, 4) || !valid(rd32(p), 12) || !rd32(rd32(p) + 8)))
        return false;
    return s4_variant_reference(p, retain ? 1 : 2);
}

uint32_t query(uint32_t key, uint32_t iid, uint32_t out) {
    if (!valid(out, 4) || !valid(iid, 16)) return bad_pointer;
    constexpr uint8_t unknown[16] = {0,0,0,0,0,0,0,0,0xc0,0,0,0,0,0,0,0x46};
    constexpr uint8_t tail[12] = {0x7d,0x54,0x1b,0x10,0x8e,0x65,8,0,0x2b,0x2b,0xd1,0x19};
    uint32_t view = 0;
    if (!memcmp(g_mem + iid, unknown, 16)) view = key;
    else if (!memcmp(g_mem + iid + 4, tail, 12)) {
        if (rd32(iid) == 0x22f03340) view = key;
        if (rd32(iid) == 0x1cf2b120) view = key + 4;
    }
    wr32(out, view);
    if (!view) return no_interface;
    ++objects.at(key).refs;
    return 0;
}

uint32_t property(Object &object, unsigned index, uint32_t p, bool get) {
    if (index == 3) {
        if (!valid(p, 16)) return bad_pointer;
        if (get) memcpy(g_mem + p, object.guid, 16);
        else memcpy(object.guid, g_mem + p, 16);
    } else if (index == 7) {
        if (!get) object.context = p;
        else if (valid(p, 4)) wr32(p, object.context);
        else return bad_pointer;
    } else {
        auto &stored = object.text[index - 4];
        if (get) {
            if (!valid(p, 4)) return bad_pointer;
            const auto copy = bstr_copy(stored);
            if (stored && !copy) return OOM;
            wr32(p, copy);
        } else {
            uint32_t units = 0;
            if (p && !wide_length(p, units)) return INVALID;
            const auto copy = p ? bstr_alloc(p, units) : 0;
            if (p && !copy) return OOM;
            bstr_free(stored);
            stored = copy;
        }
    }
    return 0;
}

template<unsigned Index>
void method(X86 *c) {
    const auto p = arg(c, 0), key = base(p);
    if (!key) return set_eax(c, Index == 1 || Index == 2 ? 0 : bad_pointer);
    if constexpr (Index == 0) set_eax(c, query(key, arg(c, 1), arg(c, 2)));
    else if constexpr (Index == 1) set_eax(c, ++objects.at(key).refs);
    else if constexpr (Index == 2) set_eax(c, release(key));
    else set_eax(c, property(objects.at(key), Index, arg(c, 1), p != key));
}

uint32_t create(uint32_t out) {
    if (!valid(out, 4)) return bad_pointer;
    wr32(out, 0);
    const auto key = heap_alloc(40, true);
    if (!key) return OOM;
    constexpr const char *names[8] = {
        "ErrorInfo_QueryInterface","ErrorInfo_AddRef","ErrorInfo_Release","ErrorInfo_GUID",
        "ErrorInfo_Source","ErrorInfo_Description","ErrorInfo_HelpFile","ErrorInfo_HelpContext"};
    constexpr void (*methods[])(X86*) = {
        method<0>,method<1>,method<2>,method<3>,method<4>,method<5>,method<6>,method<7>};
    wr32(key, key + 8);
    wr32(key + 4, key + 8);
    for (unsigned i = 0; i < 8; ++i) {
        const auto fn = imports_alloc_trampoline("oleaut32.dll", names[i], methods[i],
                                                i == 0 ? 3 : i <= 2 ? 1 : 2);
        if (!fn) {
            heap_free(key);
            return OOM;
        }
        wr32(key + 8 + i * 4, fn);
    }
    objects.emplace(key, Object{});
    wr32(out, key);
    return 0;
}
uint32_t take(uint32_t tid) {
    const auto it = slots.find(tid);
    if (it == slots.end()) return 0;
    const auto p = it->second;
    slots.erase(it);
    return p;
}
void detach() {
    reference(take(guest_current_thread_id()), false);
}
uint32_t store(uint32_t p) {
    const auto tid = guest_current_thread_id();
    if (!reference(p, true)) return INVALID;
    const auto previous = take(tid);
    if (p) slots[tid] = p;
    // An external Release can re-enter and replace this thread's slot.
    reference(previous, false);
    return 0;
}
} // namespace error_info

void o_CreateErrorInfo(X86 *c) {
    set_eax(c, error_info::create(arg(c, 0)));
}
void o_SetErrorInfo(X86 *c) {
    set_eax(c, arg(c, 0) ? INVALID : error_info::store(arg(c, 1)));
}
void o_GetErrorInfo(X86 *c) {
    const auto out = arg(c, 1);
    if (arg(c, 0) || !valid(out, 4)) return set_eax(c, INVALID);
    const auto p = error_info::take(guest_current_thread_id());
    wr32(out, p);
    set_eax(c, p ? 0 : 1);
}
