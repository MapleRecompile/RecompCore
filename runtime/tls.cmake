# Called after the project's checked, single-match snapshot_replace helper.
# Free-running calls may only touch the calling thread's state. Use an
# atomic bitmap for slot checks outside the scheduler baton.
snapshot_replace("bool g_tls_used[TLS_SLOTS] = {false};"
                 "std::atomic<bool> g_tls_used[TLS_SLOTS]{};")
foreach(base IN ITEMS "cur_tls_base()" "t_me->tls")
    if(base STREQUAL "t_me->tls")
        set(guard "    if (i >= TLS_SLOTS || !g_tls_used[i]) return false;")
    else()
        set(guard "    if (i >= TLS_SLOTS || !g_tls_used[i]) {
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
