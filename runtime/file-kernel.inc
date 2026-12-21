// Synchronous files only. Validate outputs before consuming bytes or seeking.
void k_ReadFile(X86 *c) {
    const auto h = arg(c, 0), buf = arg(c, 1), count = arg(c, 2), out = arg(c, 3);
    auto fail = [&](uint32_t error) { set_last_error(error); set_eax(c, 0); };
    if (out && !gm_valid(out, 4)) return fail(998);
    if (out) wr32(out, 0);
    HObj *file = handle_get(h, H_FILE);
    if (!file) {
        if (handle_get(h, H_STD)) return set_eax(c, 1);
        return fail(6);
    }
    if (arg(c, 4)) return fail(50);
    if (!count) return set_eax(c, 1);
    if (!buf || !gm_valid(buf, count)) return fail(998);
    const auto n = file_read(file, g_mem + buf, count);
    if (n < 0) return fail(5);
    if (out) wr32(out, uint32_t(n));
    set_eax(c, 1);
}

void k_SetFilePointer(X86 *c) {
    HObj *file = handle_get(arg(c, 0), H_FILE);
    const auto low = arg(c, 1), high = arg(c, 2), origin = arg(c, 3);
    auto fail = [&](uint32_t error) { set_last_error(error); set_eax(c, UINT32_MAX); };
    if (!file) return fail(6);
    if (high && !gm_valid(high, 4)) return fail(998);
    if (origin > 2) return fail(87);
    // Sign-extend only the high word when both words are supplied.
    const int64_t delta = high ? int64_t(int32_t(rd32(high))) * 4294967296LL + low : int32_t(low);
    constexpr int64_t limit = 9007199254740991LL; // common exact JS/Wasm range
    if (delta < -limit || delta > limit) return fail(87);
    int64_t base = 0;
    if (origin == 1) {
        base = os_fd_seek(file->fd, 0, OS_SEEK_CUR);
        if (base < 0) return fail(5);
    } else if (origin == 2) {
        OsStat info{};
        if (os_fd_stat(file->fd, &info)) return fail(5);
        if (info.size > uint64_t(limit)) return fail(87);
        base = int64_t(info.size);
    }
    if (base > limit || delta > limit - base) return fail(87);
    const auto pos = base + delta;
    if (pos < 0) return fail(131);
    if (!high && pos > UINT32_MAX) return fail(87);
    if (os_fd_seek(file->fd, pos, OS_SEEK_SET) != pos) return fail(5);
    if (high) wr32(high, uint32_t(pos >> 32));
    if (uint32_t(pos) == UINT32_MAX) set_last_error(0);
    set_eax(c, uint32_t(pos));
}
