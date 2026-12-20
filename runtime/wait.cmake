# Host handles, scheduling and the choice of waiter stay in the project.
# Both the immediate check and the deferred wake must consume identically.
string(PREPEND S4_KERNEL_CODE "#include \"${CMAKE_CURRENT_LIST_DIR}/wait.hpp\"\n")
snapshot_replace("if (!count || count > MAXIMUM_WAIT_OBJECTS_) {"
                 "if (!core_valid_wait_handles(handles_, count)) {")
function(core_wait_replace first last replacement)
    string(FIND "${S4_KERNEL_CODE}" "${first}" begin)
    string(FIND "${S4_KERNEL_CODE}" "${last}" end)
    if(begin LESS 0 OR NOT end GREATER begin)
        message(FATAL_ERROR "Unexpected wait boundary: ${first}")
    endif()
    math(EXPR size "${end} - ${begin}")
    string(SUBSTRING "${S4_KERNEL_CODE}" ${begin} ${size} original)
    string(SHA256 fingerprint "${original}")
    if(NOT fingerprint STREQUAL "${ARGV3}")
        message(FATAL_ERROR "Pinned wait implementation changed")
    endif()
    snapshot_replace("${original}" "${replacement}")
    set(S4_KERNEL_CODE "${S4_KERNEL_CODE}" PARENT_SCOPE)
endfunction()
core_wait_replace("        if (t->wait_all) {" "    } else if (t->wait_kind == W_CRITSEC) {"
[=[        if (!core_try_wait(t->wait_h, t->wait_n, t->wait_all, t->id,
                           core_wait_probe(t->wait_h, t->wait_n, t->wait_all), object_take, t->wait_result))
            return false;
]=] "5fe2e870b60e480889c8e67334f17d2895d2a02e35a2f13672be7e7e6de57687")
core_wait_replace("    bool ready = true, abandoned = false;" "    if (timeout_ms == 0) {\n        g_sched_m.unlock();"
[=[    uint32_t result = 0;
    if (core_try_wait(handles_, count, wait_all, me->id,
                      core_wait_probe(handles_, count, wait_all), object_take, result)) {
        g_sched_m.unlock();
        return result;
    }
]=] "7d8d2d2374eed10077ed0583cae4f027b50fdded4e13da103f11cd258722809c")

# Commit acquisitions before a guest can reset or poll the signalled object.
# Keep host signals, timer callbacks and other wait kinds on their existing path.
snapshot_replace("void sched_wake_all() {" [=[void core_signal_waiters(uint32_t h) {
    std::lock_guard<std::mutex> guard(g_sched_m);
    if (sched_holds_baton_locked()) {
        const double now = sched_now();
        for (GuestThread *t : threads()) {
            if (!t->blocked || t->wait_kind != W_OBJECTS) continue;
            for (uint32_t i = 0; i < t->wait_n; ++i) {
                if (handle_any(t->wait_h[i]) != handle_any(h)) continue;
                if (t->has_deadline && now >= t->deadline) {
                    t->wait_result = 0x102;
                    t->blocked = t->has_deadline = false;
                    t->wait_kind = W_NONE;
                    t->wait_n = 0;
                } else {
                    sched_satisfy_locked(t);
                }
                break;
            }
        }
    }
    sched_notify_object_locked();
}

void sched_wake_all() {]=])
core_wait_replace("void k_CreateSemaphoreA(X86 *c) {" "void k_CreateEventA(X86 *c) {"
[=[void core_signal_waiters(uint32_t h);

void k_CreateSemaphoreA(X86 *c) {
    int32_t count = (int32_t)arg(c, 1), limit = (int32_t)arg(c, 2);
    if (count < 0 || limit <= 0 || count > limit) {
        set_last_error(87);
        set_eax(c, 0);
        return;
    }
    const std::string name = gm_str(arg(c, 3));
    if (reuse_named_object(c, name, H_SEM)) return;
    uint32_t h = handle_new(H_SEM);
    handles()[h].object_name = name;
    set_last_error(ERROR_SUCCESS_);
    handles()[h].count = count;
    handles()[h].max_count = limit;
    set_eax(c, h);
}

void k_ReleaseSemaphore(X86 *c) {
    uint32_t h = arg(c, 0), previous = arg(c, 2);
    int32_t n = (int32_t)arg(c, 1);
    HObj *o = handle_get(h, H_SEM);
    uint32_t error = 0;
    if (!o) error = ERROR_INVALID_HANDLE_;
    else if (n <= 0) error = 87;
    else if (int64_t(o->count) + n > o->max_count) error = 298;
    else if (previous && !gm_valid(previous, 4)) error = 998;
    if (error) {
        set_last_error(error);
        set_eax(c, 0);
        return;
    }
    if (previous) wr32(previous, (uint32_t)o->count);
    o->count += n;
    core_signal_waiters(h);
    set_eax(c, 1);
}

]=] "a626c69789144ca621d4bd7b9d479a73cdb3de3933f9c415c55a2aac9f37d5bf")
core_wait_replace("void k_ResetEvent(X86 *c) {" "void k_CreateMutexA(X86 *c) {"
[=[void k_ResetEvent(X86 *c) {
    HObj *o = handle_get(arg(c, 0), H_EVENT);
    if (o) o->signalled = false;
    else set_last_error(ERROR_INVALID_HANDLE_);
    set_eax(c, o ? 1 : 0);
}
]=] "d5e79d780c84ebf866acf8e95e517ceecca1c1355ef8af1d460d2a16e98a7be6")
core_wait_replace("void k_ReleaseMutex(X86 *c) {" "// PulseEvent: the event"
[=[void k_ReleaseMutex(X86 *c) {
    uint32_t h = arg(c, 0);
    HObj *o = handle_get(h, H_MUTEX);
    if (!o || o->owner_tid != cur_thread_id() || !o->owner_recursion) {
        set_last_error(o ? 288 : ERROR_INVALID_HANDLE_);
        set_eax(c, 0);
        return;
    }
    if (!--o->owner_recursion) {
        o->owner_tid = 0;
        core_signal_waiters(h);
    }
    set_eax(c, 1);
}

]=] "dc64d49dbccf3816c86d49be551a7f2f1287f9a777c3af1136dffb1e80a4e931")
core_wait_replace("void k_SetEvent(X86 *c) {" "void k_WaitForSingleObject(X86 *c) {"
[=[void k_SetEvent(X86 *c) {
    uint32_t h = arg(c, 0);
    HObj *o = handle_get(h, H_EVENT);
    if (o) {
        o->signalled = true;
        core_signal_waiters(h);
    } else set_last_error(ERROR_INVALID_HANDLE_);
    set_eax(c, o ? 1 : 0);
}

]=] "442bdd0fbb894ef9e694b69fb2899045efe03138d4c2540f1b4c5330be0b5ddf")

# The first map entry holds the shared state until the last close. Reopening
# a named sync object creates a distinct handle, never another copy of it.
snapshot_replace("    uint32_t references = 1;" [=[    uint32_t references = 1;
    uint32_t core_target = 0;
    bool core_closed = false;]=])
snapshot_replace([=[HObj *handle_get(uint32_t h, HKind kind) {
    auto it = handles().find(h);
    if (it == handles().end() || it->second.kind != kind)
        return nullptr;
    return &it->second;
}
HObj *handle_any(uint32_t h) {
    auto it = handles().find(h);
    return it == handles().end() ? nullptr : &it->second;
}]=] [=[HObj *handle_any(uint32_t h) {
    auto it = handles().find(h);
    if (it == handles().end() || it->second.core_closed) return nullptr;
    if (it->second.core_target) it = handles().find(it->second.core_target);
    return it == handles().end() ? nullptr : &it->second;
}
HObj *handle_get(uint32_t h, HKind kind) {
    HObj *o = handle_any(h);
    return o && o->kind == kind ? o : nullptr;
}]=])
snapshot_replace("        set_eax(c, entry.first);" [=[        if (kind == H_EVENT || kind == H_MUTEX || kind == H_SEM) {
            uint32_t alias = handle_new(kind);
            handles()[alias].core_target = entry.first;
            set_eax(c, alias);
        } else {
            set_eax(c, entry.first);
        }]=])
snapshot_replace("    if (--o->references)" [=[    if (o->kind == H_EVENT || o->kind == H_MUTEX || o->kind == H_SEM) {
        const uint32_t target = handles().at(handle).core_target;
        if (target) handles().erase(handle);
        else o->core_closed = true;
        if (!--o->references) handles().erase(target ? target : handle);
        return true;
    }
    if (--o->references)]=])
# CloseHandle must not erase an object managed by another release API.
# Check the whole array before wait-any can consume an earlier signal.
snapshot_replace("    if (!win32_close_handle(arg(c, 0))) {" [=[    const uint32_t h = arg(c, 0);
    HObj *o = handle_any(h);
    if (!o || o->kind == H_HEAP || o->kind == H_FIND || o->kind == H_MODULE ||
        !win32_close_handle(h)) {]=])
snapshot_replace("        if (!handle_any(handles_[i])) {" [=[        HObj *o = handle_any(handles_[i]);
        if (!o || o->kind == H_HEAP || o->kind == H_FIND || o->kind == H_MODULE ||
            o->kind == H_MAPPING) {]=])
foreach(pair IN ITEMS "HeapDestroy,H_HEAP" "FindClose,H_FIND")
    string(REPLACE "," ";" parts "${pair}")
    list(GET parts 0 api)
    list(GET parts 1 kind)
    set(invalid "!handle_get(arg(c, 0), ${kind})")
    if(kind STREQUAL "H_HEAP")
        string(APPEND invalid " || arg(c, 0) == g_process_heap")
    endif()
    set(prefix "void k_${api}(X86 *c) {\n    handles().erase(arg(c, 0));")
    snapshot_replace("${prefix}" "void k_${api}(X86 *c) {
    if (${invalid}) {
        set_last_error(ERROR_INVALID_HANDLE_);
        set_eax(c, 0);
        return;
    }
    handles().erase(arg(c, 0));")
endforeach()

# Different handles may share a consumable object. Reserve enough units for
# every alias before the first take, including on a deferred retry.
snapshot_replace("bool sched_satisfy_locked(GuestThread *t) {" [=[auto core_wait_probe(const uint32_t *ids, uint32_t n, bool all) {
    return [=](uint32_t h, uint32_t tid) {
        if (!object_available(h, tid)) return false;
        HObj *o = handle_any(h);
        if (!all || o->references == 1) return true;
        if (o->kind != H_SEM && (o->kind != H_EVENT || o->manual_reset)) return true;
        int32_t units = o->kind == H_SEM ? o->count : 1;
        for (uint32_t i = 0; i < n; ++i)
            if (handle_any(ids[i]) == o && --units < 0) return false;
        return true;
    };
}

bool sched_satisfy_locked(GuestThread *t) {]=])

# A named open never creates a missing event. Reuse the same alias path as
# CreateEvent so signalling, wait reservations and final close stay coherent.
snapshot_replace("void k_CreateEventA(X86 *c) {" [=[void k_OpenEventW(X86 *c) {
    uint32_t p = arg(c, 2);
    if (!p || !gm_valid(p, 2)) {
        set_last_error(87);
        set_eax(c, 0);
        return;
    }
    const auto name = gm_wstr(p);
    if (!reuse_named_object(c, name, H_EVENT)) {
        set_last_error(ERROR_FILE_NOT_FOUND_);
        set_eax(c, 0);
    } else if (c->r[R_EAX]) {
        set_last_error(ERROR_SUCCESS_);
    }
}

void k_CreateEventA(X86 *c) {]=])
snapshot_replace([=[    {"KERNEL32.dll", "CreateEventA", 4, k_CreateEventA},]=]
                 [=[    {"KERNEL32.dll", "OpenEventW", 3, k_OpenEventW},
    {"KERNEL32.dll", "CreateEventA", 4, k_CreateEventA},]=])

# Validate the output slot before giving up the scheduler baton. Retain the
# kit's second handle lookup since another thread can close it during yield.
snapshot_replace([=[void k_GetExitCodeThread(X86 *c) {
    HObj *o = handle_get(arg(c, 0), H_THREAD);
    uint32_t p = arg(c, 1);]=]
[=[void k_GetExitCodeThread(X86 *c) {
    HObj *o = handle_get(arg(c, 0), H_THREAD);
    uint32_t p = arg(c, 1);
    if (o && (!p || !gm_valid(p, 4))) {
        set_last_error(998);
        set_eax(c, 0);
        return;
    }]=])
