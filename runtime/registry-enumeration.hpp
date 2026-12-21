#pragma once

namespace {
// Check the guest ranges before mutating the kit store or allocating a key.
bool registry_name_valid(uint32_t p, bool wide = true)
{
    if (!p) return true;
    const unsigned step = wide ? 2 : 1;
    for (unsigned i = 0; i <= 16383 && gm_valid(p, step); ++i, p += step)
        if (!(wide ? rd16(p) : g_mem[p])) return true;
    return false;
}

std::string registry_ansi(uint32_t p)
{
    return p ? gm_str(p, 16384) : std::string();
}

void reg_open_ansi_impl(X86 *c, bool extended)
{
    const auto out = arg(c, extended ? 4 : 2);
    if (!out || !gm_valid(out, 4) || (extended && arg(c, 2)) ||
        !registry_name_valid(arg(c, 1), false))
        return set_eax(c, 87);
    a_RegOpenKeyEx(c, arg(c, 0), registry_ansi(arg(c, 1)), out);
}
void reg_open_ansi(X86 *c) { reg_open_ansi_impl(c, false); }
void reg_open_ex_ansi(X86 *c) { reg_open_ansi_impl(c, true); }

void reg_create_ansi(X86 *c)
{
    const auto out = arg(c, 7), disposition = arg(c, 8);
    if (!out || !gm_valid(out, 4) || (disposition && !gm_valid(disposition, 4)) ||
        arg(c, 2) || !arg(c, 1) || !registry_name_valid(arg(c, 1), false))
        return set_eax(c, 87);
    reg_create(c, registry_ansi(arg(c, 1)));
}

void reg_query_ansi(X86 *c)
{
    if (arg(c, 2) || !registry_name_valid(arg(c, 1), false)) return set_eax(c, 87);
    reg_query(c, registry_ansi(arg(c, 1)), false);
}

void reg_set_ansi(X86 *c)
{
    const auto type = arg(c, 3), data = arg(c, 4), bytes = arg(c, 5);
    if (arg(c, 2) || !registry_name_valid(arg(c, 1), false) ||
        (bytes && !data) || (data && !gm_valid(data, bytes ? bytes : 1)) ||
        ((type == 4 || type == 5) && bytes != 4))
        return set_eax(c, 87);
    reg_set(c, registry_ansi(arg(c, 1)), false);
}

void reg_close_checked(X86 *c)
{
    const auto key = arg(c, 0);
    if (!hive_name(key) && !regkeys().count(key)) return set_eax(c, 6);
    a_RegCloseKey(c);
}

void reg_open_wide(X86 *c)
{
    const auto out = arg(c, 4);
    if (!out || !gm_valid(out, 4) || arg(c, 2) || !registry_name_valid(arg(c, 1)))
        return set_eax(c, 87);
    a_RegOpenKeyExW(c);
}

void reg_create_wide(X86 *c)
{
    const auto out = arg(c, 7), disposition = arg(c, 8);
    if (!out || !gm_valid(out, 4) || (disposition && !gm_valid(disposition, 4)) ||
        arg(c, 2) || !arg(c, 1) || !registry_name_valid(arg(c, 1)))
        return set_eax(c, 87);
    a_RegCreateKeyExW(c);
}

void reg_query_wide(X86 *c)
{
    if (arg(c, 2) || !registry_name_valid(arg(c, 1))) return set_eax(c, 87);
    a_RegQueryValueExW(c);
}

void reg_set_wide(X86 *c)
{
    const auto type = arg(c, 3), data = arg(c, 4), bytes = arg(c, 5);
    if (arg(c, 2) || !registry_name_valid(arg(c, 1)) ||
        (bytes && !data) || (data && !gm_valid(data, bytes ? bytes : 1)) ||
        ((type == 4 || type == 5) && bytes != 4))
        return set_eax(c, 87);
    reg_set(c, gm_wstr(arg(c, 1)), true);
}

void reg_enum_value_ansi(X86 *cpu)
{
    const auto output = arg(cpu, 2), length = arg(cpu, 3);
    if (!output || !length || arg(cpu, 4) || !gm_valid(length, 4)) return set_eax(cpu, 87);

    const auto path = key_path(arg(cpu, 0), "");
    if (path.empty()) return set_eax(cpu, 6);
    const auto key = regstore().find(path);
    const auto index = arg(cpu, 1);
    if (key == regstore().end() || index >= key->second.size()) return set_eax(cpu, 259);

    auto value = key->second.begin();
    std::advance(value, index);
    const auto name_size = uint32_t(value->first.size());
    if (rd32(length) <= name_size) return set_eax(cpu, 234);
    if (!gm_valid(output, name_size + 1)) return set_eax(cpu, 87);
    const auto result = reg_read_value(value->second, false, arg(cpu, 5), arg(cpu, 6), arg(cpu, 7));
    if (result) return set_eax(cpu, result);

    gm_put_str(output, value->first.c_str(), name_size + 1);
    wr32(length, name_size);
    set_eax(cpu, 0);
}

void reg_delete_value_ansi(X86 *cpu)
{
    const auto path = key_path(arg(cpu, 0), "");
    if (path.empty()) return set_eax(cpu, 6);
    const auto key = regstore().find(path);
    if (!registry_name_valid(arg(cpu, 1), false)) return set_eax(cpu, 87);
    const auto name = registry_ansi(arg(cpu, 1));
    if (key == regstore().end() || !key->second.erase(name)) return set_eax(cpu, 2);
    g_registry_dirty = true;
    set_eax(cpu, 0);
}

void reg_query_default_value_ansi(X86 *cpu)
{
    const auto subkey = arg(cpu, 1);
    if (!registry_name_valid(subkey, false)) return set_eax(cpu, 87);
    const auto path = key_path(arg(cpu, 0), registry_ansi(subkey));
    if (path.empty()) return set_eax(cpu, 6);
    const auto key = regstore().find(path);
    if (key == regstore().end()) return set_eax(cpu, 2);
    const auto value = key->second.find("");
    if (value == key->second.end()) return set_eax(cpu, 2);
    set_eax(cpu, reg_read_value(value->second, false, 0, arg(cpu, 2), arg(cpu, 3)));
}
}

void s5_register_registry()
{
    const ImportShim shims[] = {
#ifndef V083_LEGACY_REGISTRY
        {"advapi32.dll", "RegOpenKeyA", 3, reg_open_ansi},
        {"advapi32.dll", "RegOpenKeyExA", 5, reg_open_ex_ansi},
        {"advapi32.dll", "RegCreateKeyExA", 9, reg_create_ansi},
        {"advapi32.dll", "RegQueryValueExA", 6, reg_query_ansi},
        {"advapi32.dll", "RegSetValueExA", 6, reg_set_ansi},
        {"advapi32.dll", "RegCloseKey", 1, reg_close_checked},
#endif
        {"advapi32.dll", "RegOpenKeyExW", 5, reg_open_wide},
        {"advapi32.dll", "RegCreateKeyExW", 9, reg_create_wide},
        {"advapi32.dll", "RegQueryValueExW", 6, reg_query_wide},
        {"advapi32.dll", "RegSetValueExW", 6, reg_set_wide},
        {"advapi32.dll", "RegEnumValueA", 8, reg_enum_value_ansi},
        {"advapi32.dll", "RegDeleteValueA", 2, reg_delete_value_ansi},
        {"advapi32.dll", "RegQueryValueA", 4, reg_query_default_value_ansi},
    };
    imports_register(shims, std::size(shims));
}
