#pragma once
// Included after the consumer's tcp backend and guest error helpers.
// Local endpoints never create a host listener or send a host datagram.
namespace local_net {
using Endpoint=v083::TcpEndpoint;
using Result=v083::SocketResult;
constexpr uint32_t loopback=0x7f000001, read_bit=1, write_bit=2, accept_bit=8,
                   connect_bit=16, close_bit=32;
struct Packet {
    Endpoint source;
    std::vector<uint8_t> bytes;
};
struct Channel {
    bool udp=false, local=false, listening=false, outbound=false;
    bool read_closed=false, write_closed=false, eof=false, writable_wait=false;
    Endpoint address{}, remote{};
    uint32_t peer=0, backlog=0, capacity=65536, send_limit=65536;
    std::vector<uint32_t> pending;
    std::vector<Packet> packets;
    std::vector<uint8_t> data;
    uint32_t queued=0;
    uint32_t event=0, mask=0, posted=0, errors[10]{};
};
std::map<uint32_t,Channel> channels;
std::map<uint32_t,bool> events;
uint32_t next_id=0x56000000;
bool enabled=false;

Channel *find(uint32_t h) {
    auto it=channels.find(h);
    return it==channels.end()?nullptr:&it->second;
}
bool local(uint32_t h) {
    auto s=find(h);
    return s && s->local;
}
void post(Channel &s,uint32_t bits,uint32_t err=0) {
    bits&=s.mask;
    if (!bits || !s.event) return;
    for (unsigned i=0;i<10;i++)
        if (bits&(1u<<i)) s.errors[i]=err;
    s.posted|=bits;
    win32_signal_event(s.event,false);
}
void notify(uint32_t window,uint32_t message,uint32_t h,uint32_t code) {
    if (window) return host_post_message(window,message,h,code);
    if (auto s=find(h)) post(*s,code&65535,code>>16);
}
void cancel(uint32_t h);
void drain();
void clear() {
    for (auto &[id,_]:channels) cancel(id);
    channels.clear();
    for (auto &[h,_]:events) win32_close_handle(h);
    events.clear();
}
Result close_channel(uint32_t h) {
    auto s=find(h);
    if (!s) return {-1,10038};
    cancel(h);
    for (auto id:s->pending) close_channel(id);
    if (auto peer=find(s->peer)) {
        peer->peer=0;
        if (!peer->eof) post(*peer,close_bit);
        peer->eof=true;
    }
    channels.erase(h);
    drain();
    return h<0x56000000 ? tcp.close(h) : Result{0};
}
bool valid(uint32_t p,uint32_t n) { return p && gm_valid(p,n); }
void store(uint32_t p,uint32_t length,Endpoint ep) {
    wr16(p,2); wr16(p+2,htons(ep.port)); wr32(p+4,htonl(ep.address));
    std::memset(g_mem+p+8,0,8); wr32(length,16);
}
bool output_ok(uint32_t p,uint32_t length) {
    return !p || (valid(length,4) && rd32(length)>=16 && valid(p,16));
}
uint32_t endpoint(uint32_t p,uint32_t n,Endpoint &ep) {
    if (!valid(p,16) || n<16 || n>INT32_MAX) return 10014;
    if (rd16(p)!=2) return 10047;
    ep={ntohl(rd32(p+4)),ntohs(rd16(p+2))};
    return 0;
}
Channel *bound(bool udp,uint16_t port) {
    for (auto &[_,s]:channels)
        if (s.udp==udp && s.address.port==port && (udp || !s.remote.port)) return &s;
    return nullptr;
}
uint32_t bind(Channel &s,Endpoint ep) {
    if (s.outbound || s.address.port) return 10022;
    if (ep.address && ep.address!=loopback) return 10049;
    if (ep.port) {
        if (bound(s.udp,ep.port)) return 10048;
    } else {
        for (unsigned port=49152;port<=65535;port++) {
            bool used=false;
            for (auto &[_,other]:channels)
                if (other.udp==s.udp && other.address.port==port) {used=true;break;}
            if (!used) {ep.port=uint16_t(port);break;}
        }
        if (!ep.port) return 10055;
    }
    s.address=ep; s.local=true;
    return 0;
}
void bind_socket(X86 *c) {
    auto s=find(arg(c,0));
    if (!s) return fail(c,10038);
    Endpoint ep{};
    if (auto err=endpoint(arg(c,1),arg(c,2),ep)) return fail(c,err);
    if (auto err=bind(*s,ep)) return fail(c,err);
    set_eax(c,0);
}
void listen_socket(X86 *c) {
    auto s=find(arg(c,0));
    if (!s) return fail(c,10038);
    if (s->udp) return fail(c,10045);
    if (!s->address.port || s->remote.port) return fail(c,10022);
    s->listening=true;
    s->backlog=std::clamp(arg(c,1),1u,128u);
    set_eax(c,0);
}
Result connect(uint32_t h,Endpoint ep) {
    auto s=find(h);
    if (!s) return {-1,10038};
    if (s->remote.port || s->listening) return {-1,10056};
    auto listener=ep.address==loopback && ep.port ? bound(false,ep.port) : nullptr;
    if (!s->local && (!listener || !listener->listening || s->outbound)) {
        auto r=tcp.connect(h,ep);
        if (!r.error || r.error==10035) s->outbound=true;
        return r;
    }
    if (ep.address!=loopback || !ep.port) return {-1,10051};
    if (!s->udp && (!listener || !listener->listening || listener->pending.size()>=listener->backlog))
        return {-1,10061};
    if (!s->address.port)
        if (auto err=bind(*s,{loopback,0})) return {-1,err};
    s->address.address=loopback;
    s->remote=ep;
    if (!s->udp) {
        s->peer=next_id++;
        auto &child=channels[s->peer];
        child.local=true; child.address=ep; child.remote=s->address; child.peer=h;
        child.capacity=listener->capacity; child.send_limit=listener->send_limit;
        listener->pending.push_back(s->peer);
        post(*listener,accept_bit);
    }
    post(*s,connect_bit|write_bit);
    return {0};
}
void accept_socket(X86 *c) {
    auto s=find(arg(c,0));
    if (!s) return fail(c,10038);
    if (!s->listening) return fail(c,s->udp?10045:10022);
    auto p=arg(c,1), n=arg(c,2);
    if (!output_ok(p,n)) return fail(c,10014);
    if (s->pending.empty()) return fail(c,10035);
    auto id=s->pending.front();
    s->pending.erase(s->pending.begin());
    if (p) store(p,n,channels.at(id).remote);
    if (!s->pending.empty()) post(*s,accept_bit);
    set_eax(c,id);
}
Result write(uint32_t h,const uint8_t *from,uint32_t n,Endpoint dest={}) {
    auto s=find(h);
    if (!s) return {-1,10038};
    if (!s->local) return tcp.send(h,from,n);
    if (s->write_closed) return {-1,10058};
    if (s->udp) {
        if (!dest.port) dest=s->remote;
        if (!dest.port) return {-1,10039};
        if (dest.address!=loopback) return {-1,10051};
        if (n>65507 || n>s->send_limit) return {-1,10040};
        if (!s->address.port)
            if (auto err=bind(*s,{loopback,0})) return {-1,err};
        Endpoint source{loopback,s->address.port};
        for (auto &[_,to]:channels) {
            if (!to.udp || to.address.port!=dest.port || to.read_closed ||
                (to.remote.port && to.remote!=source)) continue;
            if (to.packets.size()<256 && n<=to.capacity-to.queued) {
                Packet packet{source,{}};
                if (n) packet.bytes.assign(from,from+n);
                to.packets.push_back(std::move(packet)); to.queued+=n;
                post(to,read_bit);
            }
            break;
        }
        return {int32_t(n)};
    }
    if (!s->remote.port) return {-1,10057};
    auto peer=find(s->peer);
    if (!peer || peer->read_closed) return {-1,10054};
    if (!n) return {0};
    auto take=std::min({n,s->send_limit,peer->capacity-uint32_t(peer->data.size())});
    if (!take) { s->writable_wait=true; return {-1,10035}; }
    peer->data.insert(peer->data.end(),from,from+take);
    post(*peer,read_bit);
    return {int32_t(take)};
}
Result read(uint32_t h,uint8_t *to,uint32_t n,bool peek,uint32_t addr=0,uint32_t length=0) {
    auto s=find(h);
    if (!s) return {-1,10038};
    if (!s->local) return tcp.receive(h,to,n,peek);
    if (s->read_closed) return {-1,10058};
    if (s->udp) {
        if (s->packets.empty()) return {-1,10035};
        auto &packet=s->packets.front();
        auto size=uint32_t(packet.bytes.size()), take=std::min(n,size);
        if (take) std::memcpy(to,packet.bytes.data(),take);
        if (addr) store(addr,length,packet.source);
        if (!peek) { s->queued-=size; s->packets.erase(s->packets.begin()); }
        if (!s->packets.empty()) post(*s,read_bit);
        return size>n ? Result{-1,10040} : Result{int32_t(take)};
    }
    if (!s->remote.port) return {-1,10057};
    if (!n || (s->data.empty() && s->eof)) return {0};
    if (s->data.empty()) return {-1,10035};
    auto take=std::min(n,uint32_t(s->data.size()));
    std::memcpy(to,s->data.data(),take);
    if (!peek) {
        s->data.erase(s->data.begin(),s->data.begin()+take);
        if (auto peer=find(s->peer); peer && peer->writable_wait) {
            peer->writable_wait=false;
            post(*peer,write_bit);
        }
    }
    if (!s->data.empty()) post(*s,read_bit);
    return {int32_t(take)};
}
void finish(X86 *c,Result r) {
    drain();
    result(c,r);
}
void datagram(X86 *c,bool writing) {
    auto h=arg(c,0), p=arg(c,1), n=arg(c,2), flags=arg(c,3), a=arg(c,4), len=arg(c,5);
    auto s=find(h);
    if (!s) return fail(c,10038);
    if (!s->udp) return fail(c,10045);
    if (n>INT32_MAX || (flags & ~(writing?0u:2u))) return fail(c,10022);
    if (n && !valid(p,n)) return fail(c,10014);
    if (writing) {
        Endpoint ep{};
        if (a) {
            if (auto err=endpoint(a,len,ep)) return fail(c,err);
            if (!ep.port) return fail(c,10022);
        }
        return finish(c,write(h,n?g_mem+p:nullptr,n,ep));
    }
    if (!output_ok(a,len)) return fail(c,10014);
    finish(c,read(h,n?g_mem+p:nullptr,n,flags&2,a,len));
}
void send_to(X86 *c) { datagram(c,true); }
void receive_from(X86 *c) { datagram(c,false); }
void options(X86 *c,bool setting) {
    auto s=find(arg(c,0));
    if (!s) return fail(c,10038);
    if (arg(c,1)!=0xffff) return fail(c,10042);
    auto code=arg(c,2), p=arg(c,3), len=arg(c,4);
    if (!valid(p,4) || (setting?len<4:(!valid(len,4) || rd32(len)<4))) return fail(c,10014);
    uint32_t *limit=nullptr;
    if (code==0x1001) limit=&s->send_limit;
    if (code==0x1002) limit=&s->capacity;
    if (setting) {
        if (!limit || s->outbound) return fail(c,10042);
        auto value=rd32(p);
        if (!value || value>1048576 || (limit==&s->capacity && value<s->queued+s->data.size()))
            return fail(c,10022);
        *limit=value;
    } else {
        uint32_t value;
        if (limit && !s->outbound) value=*limit;
        else if (code==0x1008) value=s->udp?2:1;
        else if (code==2) value=s->listening;
        else return fail(c,10042);
        wr32(p,value); wr32(len,4);
    }
    set_eax(c,0);
}
void set_option(X86 *c) { options(c,true); }
void get_option(X86 *c) { options(c,false); }

void event_error(X86 *c,uint32_t error) {
    socket_state().error=error;
    set_eax(c,0);
}
void create_event(X86 *c) {
    if (!references) return event_error(c,10093);
    auto h=win32_create_event(true,false);
    if (!h) return event_error(c,10055);
    events.emplace(h,true);
    set_eax(c,h);
}
bool in_use(uint32_t ev);
void change_event(X86 *c,int op) {
    auto h=arg(c,0);
    if (!events.contains(h)) return event_error(c,6);
    if (!op) {
        if (in_use(h)) return event_error(c,10036);
        if (!win32_close_handle(h)) return event_error(c,6);
        events.erase(h);
        for (auto &[id,s]:channels) if (s.event==h) {
            s.mask=s.event=s.posted=0;
            if (!s.local) tcp.select_events(id,0,0,0);
        }
    } else if (!(op>0?win32_signal_event(h,false):win32_reset_event(h)))
        return event_error(c,6);
    set_eax(c,1);
}
void close_event(X86 *c) { change_event(c,0); }
void set_event(X86 *c) { change_event(c,1); }
void reset_event(X86 *c) { change_event(c,-1); }

void event_select(X86 *c) {
    auto h=arg(c,0), ev=arg(c,1), mask=arg(c,2);
    auto s=find(h);
    if (!s) return fail(c,10038);
    if (mask && !events.contains(ev)) return fail(c,6);
    if (mask&~(read_bit|write_bit|connect_bit|accept_bit|close_bit)) return fail(c,10022);
    if (!s->local) {
        auto r=tcp.select_events(h,0,0,mask&~accept_bit);
        if (r.error) return result(c,r);
    }
    s->event=mask?ev:0; s->mask=mask; s->posted=0;
    std::memset(s->errors,0,sizeof s->errors);
    if (!s->pending.empty()) post(*s,accept_bit);
    if (!s->data.empty() || !s->packets.empty()) post(*s,read_bit);
    if ((s->udp || s->remote.port) && !s->write_closed && !s->writable_wait) post(*s,write_bit);
    if (s->eof) post(*s,close_bit);
    set_eax(c,0);
}
void enum_events(X86 *c) {
    auto h=arg(c,0), ev=arg(c,1), out=arg(c,2);
    auto s=find(h);
    if (!s) return fail(c,10038);
    if (!valid(out,44)) return fail(c,10014);
    if (!s->local) tcp.pump(notify);
    if (ev && (!events.contains(ev) || !win32_reset_event(ev))) return fail(c,6);
    wr32(out,s->posted);
    for (unsigned i=0;i<10;i++) wr32(out+4+i*4,s->errors[i]);
    s->posted=0;
    std::memset(s->errors,0,sizeof s->errors);
    set_eax(c,0);
}
void wait_events(X86 *c) {
    auto count=arg(c,0), list=arg(c,1), all=arg(c,2), timeout=arg(c,3);
    if (!count || count>64 || !valid(list,4*count)) return fail(c,10022);
    if (arg(c,4)) return fail(c,10045); // No alertable APC dispatch.
    uint32_t ids[64];
    for (unsigned i=0;i<count;i++) {
        ids[i]=rd32(list+4*i);
        if (!events.contains(ids[i])) return fail(c,6);
        for (unsigned j=0;j<i;j++) if (ids[j]==ids[i]) return fail(c,10022);
    }
    for (;;) {
        tcp.pump(notify);
        // A guest wait yields to the cooperative scheduler. Poll the external
        // transport between slices even when no window message pump is running.
        auto slice=std::min(timeout,10u);
        auto status=guest_wait_objects(ids,count,all!=0,slice);
        if (status==UINT32_MAX) return fail(c,6);
        if (status!=258 || timeout==slice) return set_eax(c,status);
        if (timeout!=UINT32_MAX) timeout-=slice;
    }
}
} // namespace local_net

namespace local_net {
// Event-based OVERLAPPED I/O for local channels. Never retain a native guest
// pointer across a yield. A request owns its descriptor snapshot, not the data.
struct Span { uint32_t base,size; };
struct Request {
    uint32_t h,ov,event,total;
    bool writing,peek;
    std::vector<Span> spans;
};
std::vector<Request> pending;
std::map<uint32_t,uint32_t> owners;
bool in_use(uint32_t ev) {
    return std::any_of(pending.begin(),pending.end(),[ev](const Request &r){return r.event==ev;});
}

Result transfer(uint32_t h,const std::vector<Span> &spans,uint32_t total,bool writing,bool peek) {
    std::vector<uint8_t> bytes(total);
    uint32_t offset=0;
    if (writing) for (const auto &part:spans) {
        std::memcpy(bytes.data()+offset,g_mem+part.base,part.size);
        offset+=part.size;
    }
    auto status=writing?write(h,bytes.data(),total):read(h,bytes.data(),total,peek);
    if (status.error) return status;
    if (status.value<0 || uint32_t(status.value)>total) return {-1,10014};
    if (!writing) for (const auto &part:spans) {
        const auto n=std::min(part.size,uint32_t(status.value)-offset);
        if (!n) break;
        std::memcpy(g_mem+part.base,bytes.data()+offset,n);
        offset+=n;
    }
    return status;
}
void complete(const Request &r,Result status) {
    wr32(r.ov+4,status.error?0:uint32_t(status.value));
    wr32(r.ov,status.error);
    if (events.contains(r.event)) win32_signal_event(r.event,false);
}
void cancel(uint32_t h) {
    for (auto it=pending.begin();it!=pending.end();) {
        if (it->h!=h) {++it;continue;}
        complete(*it,{-1,995}); // WSA_OPERATION_ABORTED
        it=pending.erase(it);
    }
    for (auto it=owners.begin();it!=owners.end();)
        if (it->second==h) it=owners.erase(it); else ++it;
}
void drain() {
    // Each completion can unblock a peer. Stop as soon as a pass makes no
    // progress. A blocked request must not be overtaken in the same direction.
    bool progress;
    do {
        progress=false;
        std::map<std::pair<uint32_t,bool>,bool> blocked;
        for (auto it=pending.begin();it!=pending.end();) {
            auto &busy=blocked[{it->h,it->writing}];
            if (busy) {++it;continue;}
            auto status=transfer(it->h,it->spans,it->total,it->writing,it->peek);
            if (status.error==10035) {busy=true;++it;continue;}
            complete(*it,status);
            it=pending.erase(it);
            progress=true;
        }
    } while (progress && !pending.empty());
}
void submit(X86 *c,std::vector<Span> spans,uint32_t total,bool writing,bool peek) {
    auto h=arg(c,0), ov=arg(c,5), out=arg(c,3);
    if (!valid(ov,20)) return fail(c,10014);
    auto event=rd32(ov+16);
    if (!events.contains(event)) return fail(c,6);
    bool queued=false;
    for (const auto &r:pending) {
        if (r.ov==ov) return fail(c,10022);
        if (h==r.h && writing==r.writing) queued=true;
    }
    if (pending.size()>=128 || (!owners.contains(ov) && owners.size()>=65536)) return fail(c,10055);
    Request r{h,ov,event,total,writing,peek,std::move(spans)};
    auto status=queued?Result{-1,10035}:transfer(h,r.spans,total,writing,peek);
    if (status.error && status.error!=10035) { owners.erase(ov); return fail(c,status.error); }
    owners[ov]=h;
    win32_reset_event(event);
    if (status.error) {
        wr32(ov,259); wr32(ov+4,0);
        pending.push_back(std::move(r));
        return fail(c,997); // WSA_IO_PENDING
    }
    complete(r,status);
    if (out) wr32(out,uint32_t(status.value));
    if (!writing) wr32(arg(c,4),0);
    drain();
    set_eax(c,0);
}
void overlapped_result(X86 *c) {
    auto h=arg(c,0), ov=arg(c,1), out=arg(c,2), wait=arg(c,3), flags=arg(c,4);
    if (!find(h)) return event_error(c,10038);
    if (!valid(ov,20) || !valid(out,4) || !valid(flags,4)) return event_error(c,10014);
    if (!owners.contains(ov) || owners.at(ov)!=h) return event_error(c,10022);
    if (rd32(ov)==259 && wait) {
        auto ev=rd32(ov+16);
        if (!events.contains(ev) || guest_wait_objects(&ev,1,false,UINT32_MAX)!=0)
            return event_error(c,6);
    }
    auto status=rd32(ov);
    if (status) return event_error(c,status==259?996:status);
    wr32(out,rd32(ov+4));
    wr32(flags,0);
    set_eax(c,1);
}
} // namespace local_net
