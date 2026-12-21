#pragma once
#include "guest_beep.hpp"
// Project adapter to the kit window table. Guest callbacks can destroy windows.
namespace guest_windows {
inline void invalid(X86 *c, unsigned code = 1400) {
    set_last_error(code);
    set_eax(c, 0);
}

inline void message_beep(X86 *c) {
    if (!guest_beep::submit || !guest_beep::submit(arg(c, 0))) return invalid(c, 21); // ERROR_NOT_READY
    set_eax(c, 1);
}

inline void title(X86 *c) {
    const auto h = arg(c, 0), out = arg(c, 1), cap = arg(c, 2);
    if (!user32::find_window(h)) return invalid(c);
    if (!out || !cap || cap > 0x7fffffffu || !gm_valid(out, cap)) return invalid(c, 87);
    set_eax(c, user32::deliver_message(c, h, 13, cap, out, false));
}

template<bool Wide>
void title_length(X86 *c) {
    auto *w = user32::find_window(arg(c, 0));
    if (!w) return invalid(c);
    // Cached titles use the same representation as the kit default procedure.
    set_eax(c, Wide ? user32::wide_units(w->title_utf8) : uint32_t(w->title_utf8.size()));
}

inline uint32_t child(uint32_t parent, uint32_t id) {
    if (!parent || !user32::find_window(parent)) return 0;
    auto list = user32::window_z_order(parent);
    for (auto i = list.rbegin(); i != list.rend(); ++i) {
        auto *w = user32::find_window(*i);
        if (w && w->id == id) return *i;
    }
    return 0;
}

inline void dialog_item(X86 *c) {
    auto h = child(arg(c, 0), arg(c, 1));
    if (!h) return invalid(c, 1421);
    set_eax(c, h);
}

inline void send_item(X86 *c) {
    auto h = child(arg(c, 0), arg(c, 1));
    if (!h) return invalid(c, 1421);
    set_eax(c, user32::deliver_message(c, h, arg(c, 2), arg(c, 3), arg(c, 4), false));
}

inline void bring_top(X86 *c) {
    const auto h = arg(c, 0);
    if (!user32::find_window(h)) return invalid(c);
    user32::reorder_window(h, 0);
    set_eax(c, 1);
}

inline void move_window(X86 *c) {
    const auto h = arg(c, 0), sp = c->r[R_ESP];
    if (!user32::find_window(h)) return invalid(c);
    // SetWindowPos takes one extra word. Keep the caller's argument frame
    // intact while it sends WM_WINDOWPOSCHANGED back into guest code.
    if (sp < 32 || !gm_valid(sp - 32, 32)) return invalid(c, 998);
    const uint32_t frame[]{rd32(sp), h, 0, arg(c, 1), arg(c, 2), arg(c, 3), arg(c, 4),
                           0x14u | (arg(c, 5) ? 0u : 8u)};
    for (unsigned i = 0; i < 8; ++i) wr32(sp - 32 + 4*i, frame[i]);
    struct Restore {
        X86 *cpu;
        uint32_t saved;
        ~Restore() { cpu->r[R_ESP] = saved; }
    } restore{c, sp};
    c->r[R_ESP] = sp - 32;
    user32::alias_ansi(c, "SetWindowPos");
}
}
