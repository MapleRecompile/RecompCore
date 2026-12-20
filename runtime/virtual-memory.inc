// Mirrors web/win32.mjs coreMemory for PAGE_READWRITE guest reservations.
// Access is still ordinary Wasm memory. The bitmap controls zeroing only.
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
