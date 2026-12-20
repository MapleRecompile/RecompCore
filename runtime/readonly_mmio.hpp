#pragma once

// Read-only disk MMIO for guest audio. Handles never expose a host pointer.
namespace readonly_mmio {
struct Stream {
    FILE *file;
    uint32_t length;
    Stream(FILE *f, uint32_t n) : file(f), length(n) {}
    Stream(const Stream &) = delete;
    ~Stream() { fclose(file); }
};
static std::map<uint32_t, Stream> streams;
static Stream *find(X86 *c)
{
    auto it = streams.find(arg(c, 0));
    return it == streams.end() ? nullptr : &it->second;
}

static void open_file(X86 *c)
{
    auto info = arg(c, 1), flags = arg(c, 2);
    set_eax(c, 0);
    if (info && !gm_valid(info, 8)) return;
    auto fail = [info](unsigned code) { if (info) wr32(info + 4, code); };
    if (flags & ~0x10070u) return fail(11); // Read, sharing and MMIO_ALLOCBUF.
    std::string name;
    if (readonly_name(arg(c, 0), name, false)) return fail(258);
    auto path = win32_host_path(name);
    OsStat st{};
    if (path.empty() || os_stat(path.c_str(), &st)) return fail(258);
    if (st.is_dir || st.size > INT32_MAX) return fail(259);
    auto file = fopen(path.c_str(), "rb");
    if (!file) return fail(259);
    static uint32_t next = 0x40004;
    while (!next || streams.count(next)) next += 4;
    auto id = next;
    next += 4;
    streams.try_emplace(id, file, uint32_t(st.size));
    if (info) wr32(info + 4, 0);
    set_eax(c, id);
}

static void close_file(X86 *c)
{
    if (arg(c, 1)) return set_eax(c, 11);
    set_eax(c, streams.erase(arg(c, 0)) ? 0 : 5);
}

static void read_file(X86 *c)
{
    auto s = find(c);
    auto dst = arg(c, 1), count = arg(c, 2);
    if (!s || count > INT32_MAX || (count && (!dst || !gm_valid(dst, count))))
        return set_eax(c, UINT32_MAX);
    auto n = count ? fread(gm_ptr(dst), 1, count, s->file) : 0;
    set_eax(c, !n && ferror(s->file) ? UINT32_MAX : uint32_t(n));
}

static void seek_file(X86 *c)
{
    auto s = find(c);
    auto origin = arg(c, 2);
    if (!s || origin > 2) return set_eax(c, UINT32_MAX);
    int64_t base = origin == 2 ? int64_t(s->length) : origin ? ftell(s->file) : 0;
    int64_t pos = base + int32_t(arg(c, 1));
    if (base < 0 || pos < 0 || pos > INT32_MAX || fseek(s->file, long(pos), SEEK_SET))
        return set_eax(c, UINT32_MAX);
    set_eax(c, uint32_t(pos));
}

static bool word(FILE *file, uint32_t &value)
{
    uint8_t b[4];
    if (fread(b, 1, 4, file) != 4) return false;
    value = b[0] | b[1] << 8 | b[2] << 16 | uint32_t(b[3]) << 24;
    return true;
}

static void descend(X86 *c)
{
    auto s = find(c);
    if (!s) return set_eax(c, 5);
    auto out = arg(c, 1), parent = arg(c, 2), flags = arg(c, 3);
    if (!out || !gm_valid(out, 20) || (parent && !gm_valid(parent, 20)) ||
        (flags && flags != 16 && flags != 32 && flags != 64)) return set_eax(c, 11);
    auto start = ftell(s->file);
    if (start < 0) return set_eax(c, 263);
    uint64_t pos = start, end = s->length;
    if (parent) {
        uint64_t offset = rd32(parent + 12), limit = offset + rd32(parent + 4);
        if (limit > end || pos < offset) return set_eax(c, 265);
        end = limit;
    }
    constexpr uint32_t riff = 0x46464952, list = 0x5453494c;
    while (pos + 8 <= end) {
        uint32_t id, size, type = 0;
        if (fseek(s->file, long(pos), SEEK_SET) || !word(s->file, id) || !word(s->file, size)) break;
        pos += 8;
        if (pos + size > end) break;
        if ((id == riff || id == list) && (size < 4 || !word(s->file, type))) break;
        if (!flags || (flags == 16 ? id == rd32(out) :
                id == (flags == 32 ? riff : list) && type == rd32(out + 8))) {
            wr32(out, id);
            wr32(out + 4, size);
            wr32(out + 8, type);
            wr32(out + 12, uint32_t(pos));
            wr32(out + 16, 0);
            return set_eax(c, 0);
        }
        pos += uint64_t(size) + (size & 1);
    }
    set_eax(c, fseek(s->file, start, SEEK_SET) ? 263 : 265);
}

static void ascend(X86 *c)
{
    auto s = find(c);
    if (!s) return set_eax(c, 5);
    auto chunk = arg(c, 1);
    if (!chunk || !gm_valid(chunk, 20) || arg(c, 2)) return set_eax(c, 11);
    uint64_t size = rd32(chunk + 4);
    uint64_t end = rd32(chunk + 12) + size + (size & 1);
    set_eax(c, end > s->length || fseek(s->file, long(end), SEEK_SET) ? 263 : 0);
}
}
