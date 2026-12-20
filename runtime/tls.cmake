# Called after the project's checked, single-match snapshot_replace helper.
# The bitmap alone cannot keep a fast write from landing after a slot was
# cleared. Serialize allocation, free and guest memory access together.
# Fast calls never wait with the baton released. Contention returns to the
# ordinary dispatcher before touching registers, LastError or the TLS array.
snapshot_replace("bool g_tls_used[TLS_SLOTS] = {false};"
                 "std::atomic<bool> g_tls_used[TLS_SLOTS]{};
std::mutex core_tls_mutex;")
foreach(op IN ITEMS Alloc Free)
    snapshot_replace("void k_Tls${op}(X86 *c) {"
                     "void k_Tls${op}(X86 *c) {
    std::lock_guard<std::mutex> held(core_tls_mutex);")
endforeach()
foreach(base IN ITEMS "cur_tls_base()" "t_me->tls")
    if(base STREQUAL "t_me->tls")
        set(guard "    std::unique_lock<std::mutex> held(core_tls_mutex, std::try_to_lock);
    if (!held || i >= TLS_SLOTS || !g_tls_used[i]) return false;")
    else()
        set(guard "    std::lock_guard<std::mutex> held(core_tls_mutex);
    if (i >= TLS_SLOTS || !g_tls_used[i]) {
        set_last_error(87);
        set_eax(c, 0);
        return;
    }")
    endif()
    snapshot_replace("    set_eax(c, i < TLS_SLOTS ? rd32(${base} + 4 * i) : 0);"
        "${guard}
    set_last_error(0);
    set_eax(c, rd32(${base} + 4 * i));")
    snapshot_replace("    if (i < TLS_SLOTS)
        wr32(${base} + 4 * i, arg(c, 1));
    set_eax(c, i < TLS_SLOTS ? 1 : 0);"
        "${guard}
    wr32(${base} + 4 * i, arg(c, 1));
    set_eax(c, 1);")
endforeach()
