# Extend the Core wait table without changing the pinned kit or its public ABI.
snapshot_replace("    bool core_closed = false;" [=[    bool core_closed = false;
    bool core_running = false, core_finished = false, core_main = false;]=])
snapshot_replace("bool reuse_named_object(X86 *c, const std::string &name, HKind kind) {" [=[uint32_t core_root(uint32_t h) {
    auto it = handles().find(h);
    if (it == handles().end()) return 0;
    return it->second.core_target ? it->second.core_target : h;
}

// The host owns a separate reference until the worker publishes its exit.
// A closed primary key remains private to the scheduler and open aliases.
HObj *core_worker_object(uint32_t h) {
    auto it = handles().find(h);
    if (it == handles().end() || it->second.kind != H_THREAD) return nullptr;
    return &it->second;
}
void core_finish_worker(uint32_t h, uint32_t result, bool ran) {
    if (auto *o = core_worker_object(h)) {
        o->exit_code = result;
        o->thread_ran = ran;
        o->core_finished = true;
        o->core_running = false;
        if (!o->references) handles().erase(h);
    }
}
bool reuse_named_object(X86 *c, const std::string &name, HKind kind) {]=])
snapshot_replace("    if (o->kind == H_EVENT || o->kind == H_MUTEX || o->kind == H_SEM) {" [=[    if (o->kind == H_THREAD || o->kind == H_EVENT || o->kind == H_MUTEX || o->kind == H_SEM) {]=])
snapshot_replace("        if (!--o->references) handles().erase(target ? target : handle);"
                 "        if (!--o->references && !o->core_running) handles().erase(target ? target : handle);")
snapshot_replace("        return o->exit_code != 0x103;" "        return o->core_finished || o->exit_code != 0x103;")
snapshot_replace("    t->spawned = true;" "    handles().at(h).core_running = true;
    t->spawned = true;")
snapshot_replace([=[        if (HObj *o = handle_any(t->handle)) {
            o->exit_code = 0;
            o->thread_ran = false;
        }]=] "        core_finish_worker(t->handle, 0, false);")
snapshot_replace([=[    if (HObj *o = handle_any(t->handle)) {
        o->exit_code = result;
        o->thread_ran = true;
    }]=] "    core_finish_worker(t->handle, result, true);")
snapshot_replace("    if (HObj *o = handle_any(t->handle)) {" "    if (HObj *o = core_worker_object(t->handle)) {")
snapshot_replace([=[        handles()[h].thread_ran = true;
        set_last_error(ERROR_NOT_ENOUGH_MEMORY_);]=] [=[        handles().erase(h);
        set_last_error(ERROR_NOT_ENOUGH_MEMORY_);]=])
foreach(op IN ITEMS Resume Suspend)
    set(prefix "void k_${op}Thread(X86 *c) {")
    string(FIND "${S4_KERNEL_CODE}" "${prefix}" start)
    if(start LESS 0)
        message(FATAL_ERROR "missing thread handler")
    endif()
    string(SUBSTRING "${S4_KERNEL_CODE}" ${start} -1 body)
    string(FIND "${body}" "\n}" end)
    string(SUBSTRING "${body}" 0 ${end} body)
    string(REPLACE "t->handle != h || !t->spawned" "t->handle != core_root(h) || !t->spawned" changed "${body}")
    if(body STREQUAL changed)
        message(FATAL_ERROR "thread lookup changed")
    endif()
    snapshot_replace("${body}" "${changed}")
endforeach()
snapshot_replace("        if (thread->handle == handle)" [=[        if (handle_get(handle, H_THREAD) && thread->handle == core_root(handle))]=])
string(APPEND S4_KERNEL_CODE [=[
void core_duplicate_handle(X86 *c) {
    const auto src = arg(c, 1), out = arg(c, 3), flags = arg(c, 6);
    auto fail = [&](uint32_t e) { set_last_error(e); set_eax(c, 0); };
    if (arg(c, 0) != 0xffffffffu || arg(c, 2) != 0xffffffffu ||
        !out || !gm_valid(out, 4) || arg(c, 5) || (flags != 2 && flags != 3))
        return fail(87);
    uint32_t root = 0;
    if (src == 0xfffffffeu) {
        if (flags != 2) return fail(87);
        auto *t = cur_thread();
        root = t->handle;
        if (!root) {
            // The main thread has no original public handle.
            for (const auto &entry : handles())
                if (entry.second.core_main) { root = entry.first; break; }
            if (!root) {
                root = handle_new(H_THREAD);
                auto &o = handles().at(root);
                o.core_main = true;
                o.exit_code = 259;
                wr32(out, root);
                return set_eax(c, 1);
            }
        }
    } else {
        if (!handle_any(src)) return fail(ERROR_INVALID_HANDLE_);
        root = core_root(src);
    }
    auto it = handles().find(root);
    if (it == handles().end()) return fail(ERROR_INVALID_HANDLE_);
    auto &o = it->second;
    if (o.kind != H_THREAD && o.kind != H_EVENT && o.kind != H_MUTEX && o.kind != H_SEM)
        return fail(ERROR_INVALID_HANDLE_);
    if (o.references == 0xffffffffu) return fail(8);
    const auto alias = handle_new(o.kind);
    handles().at(alias).core_target = root;
    ++o.references;
    if (flags == 3) win32_close_handle(src);
    wr32(out, alias);
    set_eax(c, 1);
}
bool core_priority_target(uint32_t h) {
    HObj *o = handle_get(h, H_THREAD);
    return o && (o->core_main || o->core_running);
}
]=])
if(TARGET v083-startup)
    target_compile_definitions(v083-startup PRIVATE V083_CORE_OBJECTS=1)
endif()
