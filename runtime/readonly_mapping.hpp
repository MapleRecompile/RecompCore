#pragma once
#include <cstdint>
#include <map>
#include <memory>
#include <string>

// Handles and views independently retain a read-only file section. The
// consumer supplies a Section owning its backing file and decoded name.
namespace recompcore {
template<class Section>
struct ReadonlyMappings {
    using Ref = std::shared_ptr<Section>;
    struct View {
        uint32_t capacity;
        uint32_t length;
        Ref section;
    };
    std::map<uint32_t,Ref> handles;
    std::map<uint32_t,View> views;
    uint32_t next = 0x51000000u;

    Ref named(const std::string &name) const {
        if (!name.empty()) {
            for (const auto &[_,section] : handles)
                if (section->name == name) return section;
            for (const auto &[_,view] : views)
                if (view.section->name == name) return view.section;
        }
        return {};
    }
    uint32_t retain(Ref section) {
        if (!section || next >= 0x52000000u) return 0;
        handles.emplace(next, std::move(section));
        return next++;
    }
    bool contains(uint32_t address, uint32_t bytes) const {
        auto it = views.upper_bound(address);
        if (it == views.begin()) return false;
        --it;
        const auto offset = address - it->first;
        return offset < it->second.length && bytes <= it->second.length - offset;
    }
};
}
