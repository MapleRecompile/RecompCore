string(PREPEND S4_KERNEL_CODE "#include <cstdint>\nbool core_heap_reserve(uint32_t, uint32_t, uint32_t);\nuint32_t core_heap_allocate(uint32_t, uint32_t, bool);\nuint32_t core_heap_resize(uint32_t, uint32_t, bool, bool);\nbool core_heap_member(uint32_t, uint32_t);\nvoid core_heap_claim(uint32_t, uint32_t);\nvoid core_heap_release(uint32_t);\n")
snapshot_replace("    set_eax(c, handle_new(H_HEAP));" [=[    const auto owner = handle_new(H_HEAP);
    if (!core_heap_reserve(owner, arg(c, 1), arg(c, 2))) {
        handles().erase(owner);
        set_last_error(ERROR_NOT_ENOUGH_MEMORY_);
        set_eax(c, 0);
        return;
    }
    set_eax(c, owner);]=])
snapshot_replace([=[    handles().erase(arg(c, 0));
    set_eax(c, 1);
}

void k_HeapAlloc(X86 *c) {]=] [=[    core_heap_release(arg(c, 0));
    handles().erase(arg(c, 0));
    set_eax(c, 1);
}

void k_HeapAlloc(X86 *c) {
    const auto heap = arg(c, 0);
    if (!handle_get(heap, H_HEAP)) {
        set_eax(c, 0);
        return;
    }]=])
snapshot_replace("    set_eax(c, heap_alloc(size, (flags & 8) != 0));" [=[    const auto p = core_heap_allocate(heap, size, (flags & 8) != 0);
    if (heap != g_process_heap) core_heap_claim(heap, p);
    set_eax(c, p);]=])
foreach(api IN ITEMS HeapFree HeapReAlloc HeapSize)
    set(failure 0)
    if(api STREQUAL "HeapSize")
        set(failure 0xffffffffu)
    endif()
    set(entry "void k_${api}(X86 *c) {")
    snapshot_replace("${entry}" "${entry}
    const auto heap = arg(c, 0);
    if (!handle_get(heap, H_HEAP) ||
        !core_heap_member(heap == g_process_heap ? 0 : heap, arg(c, 2))) {
        set_eax(c, ${failure});
        return;
    }")
endforeach()
snapshot_replace("    set_eax(c, heap_realloc(ptr, size, (flags & 8) != 0));"
    "    set_eax(c, core_heap_resize(ptr, size, (flags & 8) != 0, (flags & 0x10) != 0));")
