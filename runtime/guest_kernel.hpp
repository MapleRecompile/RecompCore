#pragma once

// Reuse the original guest shims without invoking another dispatcher or
// popping its arguments. The wrapper owns the outer stdcall frame.
static void guest_kernel_base(X86 *c, const char *name)
{
    for (size_t i = 0; i < g_kernel32_shim_count; ++i) {
        const auto &entry = g_kernel32_shims[i];
        if (entry.fn && entry.argc_stdcall == 1 && std::string_view(entry.name) == name)
            return entry.fn(c);
    }
    set_last_error(127);
    set_eax(c, 0);
}

struct GuestStandardHandles {
    uint32_t value[3]{};
    bool assigned[3]{};
};
static GuestStandardHandles guest_streams;

static void guest_standard_handle(X86 *c, bool writing)
{
    const auto slot = uint32_t(-10) - arg(c, 0);
    if (slot >= 3) {
        set_last_error(87);
        set_eax(c, writing ? 0 : UINT32_MAX);
    } else if (writing) {
        // Windows stores the raw handle, including NULL. It does not close
        // the previous handle or validate the replacement during assignment.
        guest_streams.value[slot] = arg(c, 1);
        guest_streams.assigned[slot] = true;
        set_eax(c, 1);
    } else if (guest_streams.assigned[slot]) {
        set_eax(c, guest_streams.value[slot]);
    } else {
        guest_kernel_base(c, "GetStdHandle");
    }
}

static void guest_get_std(X86 *c) { guest_standard_handle(c, false); }
static void guest_set_std(X86 *c) { guest_standard_handle(c, true); }

static bool guest_library_request(X86 *c, bool wide)
{
    // The mapped guest has no alternate DLL search paths or datafile views.
    const auto p = arg(c, 0);
    if (!p || arg(c, 1) || arg(c, 2)) return false;
    // Validate the entire name used by both the XP projection and the kit.
    const unsigned step = wide ? 2 : 1;
    for (unsigned i = 0; i < 260; ++i) {
        const auto address = p + step * i;
        if (address < p || !gm_valid(address, step)) return false;
        if (!(wide ? rd16(address) : rd8(address))) return i != 0;
    }
    return false;
}

static void guest_load_extended(X86 *c, bool wide)
{
    if (!guest_library_request(c, wide)) {
        set_last_error(87);
        set_eax(c, 0);
        return;
    }
    guest_kernel_base(c, wide ? "LoadLibraryW" : "LoadLibraryA");
}

static void guest_load_a(X86 *c) { guest_load_extended(c, false); }
static void guest_load_w(X86 *c) { guest_load_extended(c, true); }

// Debug events belong to this guest, independently of browser developer tools.
namespace guest_debugger {
using Receiver = void (*)(const char *, const uint32_t *);
inline Receiver receiver = nullptr;
inline bool attach(Receiver sink) {
    if (!sink || receiver) return false;
    receiver = sink;
    return true;
}
inline void detach(Receiver sink) {
    if (receiver == sink) receiver = nullptr;
}
}

static void guest_debug_present(X86 *c) {
    set_eax(c, guest_debugger::receiver != nullptr);
}

static void guest_debug_output(X86 *c) {
    if (auto sink = guest_debugger::receiver) {
        uint32_t regs[8];
        for (unsigned i=0; i<8; ++i) regs[i]=c->r[i];
        sink(gm_str(arg(c, 0)).c_str(), regs);
    }
    guest_kernel_base(c, "OutputDebugStringA");
}
