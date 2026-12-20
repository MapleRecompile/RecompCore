#pragma once
// Include beside the guest Winsock shims. Each cooperative thread owns
// separate hostent, servent and dotted-quad buffers. No host DNS queries.
struct SocketScratch {
    uint32_t block=0, error=0;
};
thread_local std::map<uint32_t,SocketScratch> socket_scratch;
SocketScratch &socket_state() { return socket_scratch[guest_current_thread_id()]; }

void release_socket_buffers()
{
    for (auto &[id,state] : socket_scratch)
        if (state.block) heap_free(state.block);
    socket_scratch.clear();
}

void database_error(X86 *cpu,uint32_t code)
{
    socket_state().error=code;
    set_eax(cpu,0);
}

uint32_t socket_buffer(X86 *cpu,unsigned offset,unsigned size)
{
    auto &entry=socket_state();
    if (!entry.block) entry.block=heap_alloc(128,true);
    if (!entry.block) {
        database_error(cpu,10055);
        return 0;
    }
    const auto p=entry.block+offset;
    std::memset(g_mem+p,0,size);
    return p;
}

bool socket_text(uint32_t p,std::string &s)
{
    for (unsigned i=0; i<256 && p && gm_valid(p,1); ++i,++p) {
        auto ch=g_mem[p];
        if (!ch) return true;
        s+=char(ch>='A' && ch<='Z'?ch+32:ch);
    }
    return false;
}

void address_text(X86 *cpu)
{
    if (!references) return database_error(cpu,10093);
    const auto addr=arg(cpu,0);
    const auto p=socket_buffer(cpu,0,16);
    if (!p) return;
    char text[16];
    std::snprintf(text,sizeof text,"%u.%u.%u.%u",addr&255,(addr>>8)&255,(addr>>16)&255,addr>>24);
    gm_put_str(p,text,16);
    set_eax(cpu,p);
}

void host_record(X86 *cpu,bool reverse)
{
    if (!references) return database_error(cpu,10093);
    const auto src=arg(cpu,0);
    std::string name="localhost";
    if (reverse) {
        if (arg(cpu,2)!=2) return database_error(cpu,10047);
        if (!src || arg(cpu,1)!=4 || !gm_valid(src,4)) return database_error(cpu,10014);
        if (rd32(src)!=0x0100007f) return database_error(cpu,11001);
    } else {
        name.clear();
        if (!socket_text(src,name)) return database_error(cpu,10014);
        if (name.empty()) name="offline";
        if (name!="localhost" && name!="offline" && name!="127.0.0.1")
            return database_error(cpu,11001);
    }
    const auto p=socket_buffer(cpu,16,48);
    if (!p) return;
    wr32(p,p+32);wr32(p+4,p+16);
    wr16(p+8,2);wr16(p+10,4);
    wr32(p+12,p+20);wr32(p+20,p+28);wr32(p+28,0x0100007f);
    gm_put_str(p+32,name.c_str(),16);
    set_eax(cpu,p);
}
void host_by_name(X86 *cpu) { host_record(cpu,false); }
void host_by_address(X86 *cpu) { host_record(cpu,true); }

void service_record(X86 *cpu,bool by_port)
{
    if (!references) return database_error(cpu,10093);
    const auto key=arg(cpu,0),proto=arg(cpu,1);
    std::string name,transport;
    if ((!by_port && !socket_text(key,name)) || (proto && !socket_text(proto,transport)))
        return database_error(cpu,10014);
    struct Service { const char *name; uint16_t port; const char *transport; };
    constexpr Service entries[]={{"domain",53,"udp"},{"domain",53,"tcp"},{"http",80,"tcp"},{"https",443,"tcp"}};
    for (const auto &s:entries) {
        if (by_port ? uint16_t(key)!=htons(s.port) : name!=s.name) continue;
        if (!transport.empty() && transport!=s.transport) continue;
        const auto p=socket_buffer(cpu,64,48);
        if (!p) return;
        wr32(p,p+20);wr32(p+4,p+16);wr16(p+8,htons(s.port));wr32(p+12,p+36);
        gm_put_str(p+20,s.name,16);gm_put_str(p+36,s.transport,12);
        return set_eax(cpu,p);
    }
    database_error(cpu,11004);
}
void service_by_name(X86 *cpu) { service_record(cpu,false); }
void service_by_port(X86 *cpu) { service_record(cpu,true); }
