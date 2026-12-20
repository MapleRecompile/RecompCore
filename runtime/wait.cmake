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
