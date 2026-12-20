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
