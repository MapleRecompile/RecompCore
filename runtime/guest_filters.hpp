#pragma once
#include <atomic>

// Like the JS dispatcher, the headless guest executes the outer handler
// when there is no filter, it declines, or it faults recursively.
namespace guest_filters {
static std::atomic<uint32_t> current{0};
static thread_local uint32_t active_depth;

static void reset() {
    current.store(0);
    active_depth=0;
}

static void exchange(X86 *c) {
    set_eax(c,current.exchange(arg(c,0)));
}

static uint32_t dispatch(X86 *c,uint32_t pointers) {
    const uint32_t target=current.load();
    if (!target) return 1;
    const uint32_t depth=recomp_callback_depth();
    // SEH may truncate a guest callback without returning through this
    // function. A later call at the original depth may enter again.
    if (active_depth && depth>=active_depth) return 1;
    active_depth=depth+1;
    const auto result=guest_call(c,target,pointers);
    active_depth=0;
    return result==UINT32_MAX?result:1;
}

static void unhandled(X86 *c) {
    set_eax(c,dispatch(c,arg(c,0)));
}

static void cpp(X86 *c) {
    // Only MSVC C++ exceptions reach the installed top-level filter.
    set_eax(c,arg(c,0)==0xe06d7363u?dispatch(c,arg(c,1)):0);
}
}
