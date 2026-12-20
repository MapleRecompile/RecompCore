// Mirrors web/win32.mjs coreMemory for PAGE_READWRITE guest reservations.
// Access is still ordinary Wasm memory. Protection is guest metadata, not a hardware trap.
static uint32_t core_vm_error(uint32_t code) {
    set_last_error(code);
    return 0;
}

static uint32_t core_vm_change(uint32_t addr, uint32_t length, bool commit) {
    auto it = vm_find(addr);
    if (it == vm_regions().end()) return core_vm_error(487);
    const uint32_t offset = addr - it->first;
    auto &region = it->second;
    if (!commit && !offset && !length) length = region.size;
    if (!length || length > region.size - offset) return core_vm_error(487);
    const uint32_t first = offset / 4096, last = (offset + length - 1) / 4096;
    for (uint32_t i = first; i <= last; ++i) {
        if (!commit || !region.pages[i])
            memset(g_mem + it->first + i * 4096, 0, 4096);
        if (!commit || !region.pages[i]) region.protection[i] = commit ? 4 : 0;
        region.pages[i] = commit;
    }
    return commit ? it->first + first * 4096 : 1;
}

static uint32_t core_vm_alloc(uint32_t addr, uint32_t length, uint32_t type, uint32_t protection) {
    if (!length || protection != 4 || !type || (type & ~0x3000u)) return core_vm_error(87);
    if (addr) return type == 0x1000 ? core_vm_change(addr, length, true) : core_vm_error(487);
    if (length > 0xfffff000u) return core_vm_error(8);
    const uint32_t size = (length + 4095) & ~4095u;
    if (size > GUEST_SIZE || GUEST_SIZE - size <= 65535) return core_vm_error(8);
    const auto base = heap_alloc(size, true, 65536);
    if (!base) return core_vm_error(8);
    auto &region = vm_regions()[base];
    region.size = size;
    region.pages.assign(size / 4096, (type & 0x1000) != 0);
    region.protection.assign(size / 4096, (type & 0x1000) ? 4 : 0);
    return base;
}

void k_VirtualAlloc(X86 *c) {
    set_eax(c, core_vm_alloc(arg(c, 0), arg(c, 1), arg(c, 2), arg(c, 3)));
}

void k_VirtualFree(X86 *c) {
    const auto addr = arg(c, 0), length = arg(c, 1), type = arg(c, 2);
    if (type == 0x4000) {
        set_eax(c, core_vm_change(addr, length, false));
        return;
    }
    auto &regions = vm_regions();
    if (type != 0x8000 || length || !regions.count(addr) || !heap_free(addr)) {
        set_eax(c, core_vm_error(87));
        return;
    }
    regions.erase(addr);
    set_eax(c, 1);
}

// The wide shim validates its normal 28-byte output before this lookup.
// Clip an ordinary heap range at the next reservation managed by this table.
static bool core_vm_query(uint32_t address, uint32_t out, uint32_t &end) {
    const auto it = vm_find(address);
    if (it == vm_regions().end()) {
        const auto next = vm_regions().upper_bound(address);
        if (next != vm_regions().end()) end = std::min(end, next->first);
        return false;
    }
    const auto &region = it->second;
    const auto page = address & ~4095u, first = (page - it->first) / 4096;
    const uint32_t protection = region.protection[first];
    uint32_t limit = first + 1;
    while (limit < region.pages.size() && region.protection[limit] == protection) ++limit;
    wr32(out, page);
    wr32(out + 4, it->first);
    wr32(out + 8, 4);
    wr32(out + 12, (limit - first) * 4096);
    wr32(out + 16, region.pages[first] ? 0x1000 : 0x2000);
    wr32(out + 20, protection);
    wr32(out + 24, 0x20000);
    return true;
}

static uint32_t core_vm_protect(uint32_t address, uint32_t size, uint32_t protection, uint32_t old) {
    if (!size || !old || !gm_valid(old, 4)) return core_vm_error(87);
    switch (protection) {
    case 1: case 2: case 4: case 16: case 32: case 64: break;
    default: return core_vm_error(87);
    }
    const auto it = vm_find(address);
    if (it == vm_regions().end()) return core_vm_error(487);
    auto &region = it->second;
    const uint32_t offset = address - it->first;
    if (size > region.size - offset) return core_vm_error(487);
    const uint32_t first = offset / 4096, last = (offset + size - 1) / 4096;
    for (uint32_t i = first; i <= last; ++i)
        if (!region.pages[i]) return core_vm_error(487);
    wr32(old, region.protection[first]);
    std::fill(region.protection.begin() + first, region.protection.begin() + last + 1, protection);
    return 1;
}
