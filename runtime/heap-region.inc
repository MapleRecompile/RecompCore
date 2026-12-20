// Fixed heaps reserve a contiguous guest range. The free index is shared,
// but allocation, coalescing and in-place growth cannot cross its boundaries.
struct CoreHeapRegion {
    uint32_t base;
    uint32_t size;
};
std::map<uint32_t, CoreHeapRegion> core_regions;

uint32_t core_region_at(uint32_t address) {
    for (const auto &[owner, region] : core_regions)
        if (address >= region.base && address - region.base < region.size)
            return owner;
    return 0;
}

bool core_same_region(uint32_t a, uint32_t b) {
    return core_region_at(a) == core_region_at(b);
}
