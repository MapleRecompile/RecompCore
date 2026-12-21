#pragma once
#include <string_view>

// DLL names are case insensitive. Keep the decorated export case sensitive
// and admit only the two guest CRTs with an installed VC8 handler alias.
inline bool core_legacy_frame(std::string_view symbol) {
    const auto split=symbol.find('!');
    if (split==symbol.npos || symbol.substr(split+1)!="__CxxFrameHandler") return false;
    const auto dll=symbol.substr(0,split);
    const auto matches=[dll](std::string_view name) {
        if (dll.size()!=name.size()) return false;
        for (size_t i=0;i<name.size();++i) {
            const auto c=dll[i];
            if ((c>='A' && c<='Z'?c+32:c)!=name[i]) return false;
        }
        return true;
    };
    return matches("msvcrt.dll") || matches("msvcr71.dll");
}
