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
                           object_available, object_take, t->wait_result))
            return false;
]=] "5fe2e870b60e480889c8e67334f17d2895d2a02e35a2f13672be7e7e6de57687")
core_wait_replace("    bool ready = true, abandoned = false;" "    if (timeout_ms == 0) {\n        g_sched_m.unlock();"
[=[    uint32_t result = 0;
    if (core_try_wait(handles_, count, wait_all, me->id, object_available, object_take, result)) {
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
                if (t->wait_h[i] != h) continue;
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
    uint32_t h = handle_new(H_SEM);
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
