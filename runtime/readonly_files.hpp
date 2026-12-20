#pragma once

// For guests with read-only file handles and no writable overlay.
static unsigned readonly_name(uint32_t p, std::string &name, bool wide = true)
{
    if (!p) return 2;
    for (unsigned i = 0; i < 260; ++i) {
        if (!gm_valid(p, (wide ? 2 : 1) * (i + 1))) return 998;
        unsigned ch = wide ? rd16(p + 2 * i) : rd8(p + i);
        if (!ch) {
            if (!i) return 2;
            name = wide ? gm_wstr(p, i) : gm_str(p, i);
            return 0;
        }
        if (ch == ':' && i == 1) {
            unsigned drive = (wide ? rd16(p) : rd8(p)) | 32;
            if (drive >= 'a' && drive <= 'z') continue;
        }
        if (ch < 32 || (ch < 128 && std::string_view("<>:\"|?*").find(char(ch)) != std::string_view::npos))
            return 123;
    }
    return 206;
}

static unsigned readonly_move_error(uint32_t from, uint32_t to)
{
    std::string source;
    for (unsigned i = 0; i < 2; ++i) {
        std::string name;
        if (unsigned error = readonly_name(i ? to : from, name)) return error;
        auto path = win32_host_path(name);
        OsStat st{};
        if (!path.empty() && !os_stat(path.c_str(), &st)) {
            if (st.is_dir) return 5;
            if (i && source != path) return 183;
            source = path;
            continue;
        }
        auto slash = name.find_last_of("/\\");
        if (slash != name.npos && slash) {
            auto parent = win32_host_path(name.substr(0, slash + 1));
            if (parent.empty() || os_stat(parent.c_str(), &st) || !st.is_dir) return 3;
        }
        if (!i) return 2;
    }
    return 5;
}

static void move_readonly_wide(X86 *c)
{
    set_last_error(readonly_move_error(arg(c, 0), arg(c, 1)));
    set_eax(c, 0);
}

static void set_readonly_file_time(X86 *c)
{
    std::string path;
    int64_t offset;
    unsigned error = 6;
    if (win32_file_handle_position(arg(c, 0), &path, &offset)) {
        error = 5;
        for (unsigned i = 1; i <= 3; ++i) {
            auto p = arg(c, i);
            if (p && !gm_valid(p, 8)) error = 998;
        }
    }
    set_last_error(error);
    set_eax(c, 0);
}

// The read-only mount cannot create, rename or change attributes. Distinguish
// lookup failures and existing destinations before reporting access denied.
enum class ReadonlyOp { Create, Remove, Attributes, Query };

static unsigned readonly_lookup(uint32_t p, bool wide, ReadonlyOp op, OsStat &st)
{
    std::string name;
    if (unsigned error = readonly_name(p, name, wide)) return error;
    auto host = win32_host_path(name);
    if (!host.empty() && !os_stat(host.c_str(), &st)) {
        if (op == ReadonlyOp::Query) return 0;
        if (op == ReadonlyOp::Create) return 183;
        if (op == ReadonlyOp::Remove && !st.is_dir) return 267;
        return 5;
    }
    auto slash = name.find_last_of("/\\");
    if (slash != name.npos && slash) {
        auto parent = win32_host_path(name.substr(0, slash + 1));
        OsStat dir{};
        if (parent.empty() || os_stat(parent.c_str(), &dir) || !dir.is_dir) return 3;
    }
    if (op == ReadonlyOp::Create) return 5;
    return op == ReadonlyOp::Remove ? 3 : 2;
}

static void readonly_change(X86 *c, bool wide, ReadonlyOp op)
{
    OsStat st{};
    set_last_error(readonly_lookup(arg(c, 0), wide, op, st));
    set_eax(c, 0);
}

static void readonly_create_a(X86 *c) { readonly_change(c, false, ReadonlyOp::Create); }
static void readonly_create_w(X86 *c) { readonly_change(c, true, ReadonlyOp::Create); }
static void readonly_remove_a(X86 *c) { readonly_change(c, false, ReadonlyOp::Remove); }
static void readonly_remove_w(X86 *c) { readonly_change(c, true, ReadonlyOp::Remove); }
static void readonly_set_a(X86 *c) { readonly_change(c, false, ReadonlyOp::Attributes); }
static void readonly_set_w(X86 *c) { readonly_change(c, true, ReadonlyOp::Attributes); }

static void readonly_metadata(uint32_t out, const OsStat &st, bool by_handle)
{
    wr32(out, (st.is_dir ? 16u : 32u) | (st.is_readonly ? 1u : 0u));
    auto time = [](uint32_t p, int64_t seconds) {
        uint64_t ticks = (uint64_t(seconds) + 11644473600ull) * 10000000ull;
        wr32(p, uint32_t(ticks));
        wr32(p + 4, uint32_t(ticks >> 32));
    };
    time(out + 4, st.ctime);
    time(out + 12, st.atime);
    time(out + 20, st.mtime);
    auto size = out + (by_handle ? 32 : 28);
    wr32(size, uint32_t(st.size >> 32));
    wr32(size + 4, uint32_t(st.size));
}

static void readonly_attributes_ex_a(X86 *c)
{
    uint32_t out = arg(c, 2);
    OsStat st{};
    unsigned error = arg(c, 1) || !out || !gm_valid(out, 36) ? 87 :
        readonly_lookup(arg(c, 0), false, ReadonlyOp::Query, st);
    if (error) set_last_error(error);
    else readonly_metadata(out, st, false);
    set_eax(c, !error);
}

static void readonly_handle_info(X86 *c)
{
    uint32_t out = arg(c, 1);
    std::string path;
    int64_t offset;
    OsStat st{};
    unsigned error = 0;
    if (!win32_file_handle_position(arg(c, 0), &path, &offset)) error = 6;
    else if (!out || !gm_valid(out, 52)) error = 998;
    else if (os_stat(path.c_str(), &st)) error = 2;
    if (error) set_last_error(error);
    else {
        readonly_metadata(out, st, true);
        wr32(out + 28, 0x1a2b3c4d); // Same volume as GetVolumeInformation.
        wr32(out + 40, 1);
        // Synthetic file identity for the immutable mount, shared across opens.
        uint64_t id = 14695981039346656037ull;
        for (unsigned char ch : path) id = (id ^ ch) * 1099511628211ull;
        wr32(out + 44, uint32_t(id >> 32));
        wr32(out + 48, uint32_t(id));
    }
    set_eax(c, !error);
}
