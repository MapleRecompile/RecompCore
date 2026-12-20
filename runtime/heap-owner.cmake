# The tag lives with the arena block. Splits and reuse construct an unowned
# block, so a CRT allocation at a recycled address cannot inherit a private heap.
s5_update_heap("    bool used;\n};" "    bool used;\n    uint32_t private_heap = 0;\n};")
s5_update_heap("    it->second.used = false;" [=[    it->second.private_heap = 0;
    it->second.used = false;]=])
s5_update_heap("    heap_free(addr);\n    return fresh;" [=[    g_blocks->at(fresh).private_heap = it->second.private_heap;
    heap_free(addr);
    return fresh;]=])
s5_update_heap("HeapStats heap_stats() {" [=[bool core_heap_member(uint32_t owner, uint32_t p) {
    return heap_owns(p) && g_blocks->at(p).private_heap == owner;
}

void core_heap_claim(uint32_t owner, uint32_t p) {
    if (p) g_blocks->at(p).private_heap = owner;
}

void core_heap_release(uint32_t owner) {
    if (!owner || !g_blocks) return;
    // A free may coalesce both neighbours and invalidate the next iterator.
    for (auto it = g_blocks->begin(); it != g_blocks->end();) {
        if (!it->second.used || it->second.private_heap != owner) {
            ++it;
            continue;
        }
        const auto p = it->first;
        heap_free(p);
        it = g_blocks->upper_bound(p);
    }
}

HeapStats heap_stats() {]=])
# Preserve the three-argument CRT entry point. Win32 can forbid the move
# fallback while retaining shrink, aligned slack and free-neighbour growth.
s5_update_heap("uint32_t heap_realloc(uint32_t addr, uint32_t new_size, bool zero) {"
    "uint32_t core_heap_resize(uint32_t addr, uint32_t new_size, bool zero, bool in_place) {")
s5_update_heap("    uint32_t fresh = heap_alloc(new_size, false);" [=[    if (in_place)
        return 0;
    uint32_t fresh = heap_alloc(new_size, false);]=])
s5_update_heap("bool core_heap_member(uint32_t owner, uint32_t p) {" [=[uint32_t heap_realloc(uint32_t addr, uint32_t new_size, bool zero) {
    return core_heap_resize(addr, new_size, zero, false);
}

bool core_heap_member(uint32_t owner, uint32_t p) {]=])

set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${CMAKE_CURRENT_LIST_DIR}/heap-region.inc")
file(READ "${CMAKE_CURRENT_LIST_DIR}/heap-region.inc" core_regions)
s5_update_heap("void heap_reset() {" "${core_regions}\nvoid heap_reset() {\n    core_regions.clear();")
s5_update_heap("uint32_t heap_alloc(uint32_t size, bool zero, uint32_t align) {"
    "static uint32_t core_allocate_in(uint32_t region, uint32_t size, bool zero, uint32_t align) {")
s5_update_heap("    auto *candidate = (align == 16 && size_class <= first_fit_size_classes)"
    "    auto *candidate = (!region && align == 16 && size_class <= first_fit_size_classes)")
s5_update_heap("        const auto [start, len] = *free_block;" [=[        const auto [start, len] = *free_block;
        if (core_region_at(start) != region)
            continue;]=])
s5_update_heap("    // Full or fragmented: the totals tell which." [=[    if (region)
        return 0;
    // Full or fragmented: the totals tell which.]=])
s5_update_heap("bool heap_owns(uint32_t addr) {" [=[uint32_t heap_alloc(uint32_t size, bool zero, uint32_t align) {
    return core_allocate_in(0, size, zero, align);
}

bool core_heap_reserve(uint32_t owner, uint32_t initial, uint32_t maximum) {
    if (!owner || (maximum && initial > maximum))
        return false;
    const uint64_t bytes = (uint64_t(maximum ? maximum : initial) + 4095) & ~uint64_t(4095);
    if (!bytes)
        return true;
    if (bytes > HEAP_ARENA_BYTES)
        return false;
    // Growable heaps share already committed guest memory. Check that
    // the initial commitment fits without relocating later allocations.
    if (!maximum) {
        if (!g_free) return false;
        for (const auto &[start, available] : *g_free)
            if (available >= bytes && !core_region_at(start))
                return true;
        return false;
    }
    const auto base = heap_alloc(uint32_t(bytes), false, 4096);
    if (!base)
        return false;
    core_regions.emplace(owner, CoreHeapRegion{base, uint32_t(bytes)});
    put_block(base, uint32_t(bytes), 0, false);
    --g_total_allocs;
    return true;
}

static bool core_heap_fits(uint32_t owner, uint32_t size) {
    auto it = core_regions.find(owner);
    return it == core_regions.end() || size < 512u * 1024;
}

uint32_t core_heap_allocate(uint32_t owner, uint32_t size, bool zero) {
    auto region = core_regions.find(owner);
    if (region != core_regions.end()) {
        if (!core_heap_fits(owner, size))
            return 0;
        return core_allocate_in(owner, size, zero, 16);
    }
    return heap_alloc(size, zero);
}

bool heap_owns(uint32_t addr) {]=])
s5_update_heap("        next->first == it->first + it->second.size) {"
    "        next->first == it->first + it->second.size && core_same_region(it->first, next->first)) {")
s5_update_heap("if (!prev->second.used && prev->first + prev->second.size == it->first) {"
    "if (!prev->second.used && prev->first + prev->second.size == it->first && core_same_region(prev->first, it->first)) {")
s5_update_heap("next->first == addr + have" "next->first == addr + have && core_same_region(addr, next->first)")
s5_update_heap("    uint32_t old_req = it->second.req;" [=[    if (!core_heap_fits(it->second.private_heap, new_size))
        return 0;
    uint32_t old_req = it->second.req;]=])
s5_update_heap("uint32_t fresh = heap_alloc(new_size, false);"
    "uint32_t fresh = core_heap_allocate(it->second.private_heap, new_size, false);")
s5_update_heap("    // A free may coalesce both neighbours" [=[    auto region = core_regions.find(owner);
    if (region != core_regions.end()) {
        const auto base = region->second.base, size = region->second.size;
        auto it = g_blocks->find(base);
        while (it != g_blocks->end() && it->first - base < size) {
            if (it->second.used) ++g_total_frees;
            drop_block(it++);
        }
        core_regions.erase(region);
        put_block(base, size, size, true);
        ++g_total_allocs;
        heap_free(base);
    }
    // A free may coalesce both neighbours]=])
s5_update_heap("if (!kv.second.used && prev_free) {"
    "if (!kv.second.used && prev_free && core_same_region(kv.first - 1, kv.first)) {")
