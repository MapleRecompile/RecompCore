#pragma once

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
