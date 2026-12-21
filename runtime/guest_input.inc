// Runs under the same guest baton as the USER32 window and keyboard tables.
using InputEdge=std::pair<uint32_t,uint32_t>;
std::set<InputEdge> input_edges;

bool has_input_queue(uint32_t id) {
    if (!id || !guest_thread_exists(id)) return false;
    for (const auto &entry:windows()) if (entry.second.thread==id) return true;
    for (const auto &message:queue()) if (message.thread==id) return true;
    return false;
}

void prune_input_edges() {
    for (auto it=input_edges.begin();it!=input_edges.end();) {
        if (!guest_thread_exists(it->first) || !guest_thread_exists(it->second))
            it=input_edges.erase(it);
        else ++it;
    }
}

bool shares_input(uint32_t a,uint32_t b) {
    if (a==b) return true;
    if (input_edges.empty()) return false;
    prune_input_edges();
    std::set<uint32_t> connected{a};
    size_t previous;
    do {
        previous=connected.size();
        for (auto [x,y]:input_edges) {
            if (connected.count(x)) connected.insert(y);
            if (connected.count(y)) connected.insert(x);
        }
    } while (connected.size()!=previous);
    return connected.count(b)!=0;
}

void attach_thread_input(X86 *c) {
    auto a=arg(c,0), b=arg(c,1);
    if (b<a) std::swap(a,b);
    prune_input_edges();
    const InputEdge edge{a,b};
    if (!a || a==b || (arg(c,2) ? !has_input_queue(a) || !has_input_queue(b)
                                  : !input_edges.count(edge))) {
        set_last_error(87);
        return set_eax(c,0);
    }
    if (arg(c,2)) input_edges.insert(edge);
    else input_edges.erase(edge);
    // Reset synchronous key state, leaving queued window messages untouched.
    std::memset(g_key_state,0,256);
    set_eax(c,1);
}

uint32_t input_focus() {
    auto *w=find_window(focus);
    return w && shares_input(guest_current_thread_id(),w->thread) ? focus : 0;
}
void queue_get_focus(X86 *c) {
    set_eax(c,input_focus());
}
void queue_set_focus(X86 *c) {
    const auto h=arg(c,0),previous=input_focus();
    auto *target=find_window(h);
    if (target && !shares_input(guest_current_thread_id(),target->thread)) {
        set_last_error(87);
        return set_eax(c,0);
    }
    if (h || previous) set_focus(c);
    set_eax(c,previous);
}
