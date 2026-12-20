#pragma once

// Match the guest wait-list validation before the scheduler probes any
// object. A duplicate handle must never consume a semaphore twice.
inline bool core_valid_wait_handles(const unsigned *handles, unsigned count) {
    if (!handles || !count || count > 64) return false;
    for (unsigned i = 0; i < count; ++i)
        for (unsigned j = 0; j < i; ++j)
            if (handles[i] == handles[j]) return false;
    return true;
}

// Called under the guest scheduler lock. Probe all objects before consuming
// any for wait-all. A blocked wait leaves the caller's saved result untouched.
template<class Available, class Take>
bool core_try_wait(const unsigned *handles, unsigned count, bool all, unsigned thread,
                   Available available, Take take, unsigned &result) {
    if (!count || count > 64) return false;
    for (unsigned i = 0; i < count; ++i) {
        if (!available(handles[i], thread)) {
            if (all) return false;
        } else if (!all) {
            result = i + (take(handles[i], thread) ? 128u : 0u);
            return true;
        }
    }
    if (!all) return false;
    result = 0;
    for (unsigned i = 0; i < count; ++i)
        if (take(handles[i], thread)) result = 128;
    return true;
}
