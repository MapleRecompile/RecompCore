#pragma once

// For guests with read-only file handles and no writable overlay.
static unsigned readonly_name(uint32_t p, std::string &name)
{
    if (!p) return 2;
    for (unsigned i = 0; i < 260; ++i) {
        if (!gm_valid(p, 2 * (i + 1))) return 998;
        unsigned ch = rd16(p + 2 * i);
        if (!ch) {
            if (!i) return 2;
            name = gm_wstr(p, i);
            return 0;
        }
        if (ch == ':' && i == 1) {
            unsigned drive = rd16(p) | 32;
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
