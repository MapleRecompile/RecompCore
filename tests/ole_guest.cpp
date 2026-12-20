#define GUEST_SIZE 1048576u
#include "clipboard.cpp"
#include "ole-sta.inc"
#include <cassert>
#include <vector>

alignas(16) static uint8_t arena[GUEST_SIZE];
uint8_t *g_mem=arena;
uint32_t g_watch_len,g_watch_base,g_dirty_count;
RecompDirty g_dirty[RECOMP_DIRTY_SLOTS];
void recomp_watch_hit(uint32_t,uint32_t,uint64_t){assert(false);}
static unsigned last;
void set_last_error(uint32_t n){last=n;}
uint32_t guest_current_thread_id(){return 1;}
[[noreturn]] void s3_unsupported_arguments(X86*){throw 1;}

static bool fail_alloc;
static std::unordered_map<uint32_t,uint32_t> live;
uint32_t heap_alloc(uint32_t n,bool zero,uint32_t align) {
    static uint32_t cursor=8192;
    auto p=(cursor+align-1)&~(align-1);
    if (fail_alloc || !gm_valid(p,n)) return 0;
    cursor=p+std::max(n,1u);
    live[p]=n;
    memset(arena+p,zero?0:0xcc,n);
    return p;
}
bool heap_free(uint32_t p){return live.erase(p);}
uint32_t heap_size(uint32_t p){return live.contains(p)?live.at(p):UINT32_MAX;}
uint32_t heap_realloc(uint32_t p,uint32_t n,bool clear) {
    auto q=heap_alloc(n,clear);
    if (q && p) {
        memcpy(arena+q,arena+p,std::min(live.at(p),n));
        assert(heap_free(p));
    }
    return q;
}

static std::unordered_map<std::string,ImportShim> imports;
static std::unordered_map<uint32_t,ImportShim> methods;
void imports_register(const ImportShim *rows,size_t n) {
    for (size_t i=0;i<n;i++) assert(imports.emplace(rows[i].name,rows[i]).second);
}
uint32_t imports_alloc_trampoline(const char *dll,const char *name,void(*fn)(X86*),uint8_t argc) {
    assert(!strcmp(dll,"ole32.dll"));
    for (auto &[pc,e]:methods) if (!strcmp(e.name,name)) {
        assert(fn==e.fn && argc==e.argc_stdcall);
        return pc;
    }
    uint32_t pc=100+methods.size();
    methods[pc]={dll,name,argc,fn};
    return pc;
}
using Args=std::vector<uint32_t>;
static uint32_t invoke(ImportShim e,const Args &args) {
    X86 c{};
    static unsigned sp=6000;
    auto stack=c.r[R_ESP]=(sp-=128);
    wr32(stack,123);
    assert(args.size()==e.argc_stdcall);
    for (unsigned i=0;i<args.size();i++) wr32(stack+4+4*i,args[i]);
    try { e.fn(&c); } catch (...) { sp+=128; throw; }
    assert(stack==c.r[R_ESP] && rd32(stack)==123);
    sp+=128;
    return c.r[R_EAX];
}
static uint32_t call(const char *api,Args args={}) { return invoke(imports.at(api),args); }
static uint32_t stream(uint32_t p,unsigned i,Args args={}) {
    args.insert(args.begin(),p);
    return invoke(methods.at(rd32(rd32(p)+4*i)),args);
}
static int releases;
uint32_t guest_call(X86*,uint32_t pc,const uint32_t *a,int n) {
    if (pc==1) {
        assert(n==3 && a[0]==800 && rd32(a[1])==0x126 && rd32(a[1]+12)==0x46000000);
        wr32(a[2],900);
        return 0;
    }
    if (pc==2) { assert(n==2 && a[0]==900 && !a[1]); return 0x80004005; }
    if (pc==3) { assert(n==1 && a[0]==900); ++releases; return 0; }
    return invoke(methods.at(pc),Args(a,a+n));
}

int main() {
    s6_register_clipboard();
    s6_register_ole();
    imports_register(sta_entries,std::size(sta_entries));
    assert(call("OleInitialize",{1})==guest_ole::invalid);
    assert(!call("OleInitialize",{0}) && call("CoInitialize",{0})==1);
    call("OleUninitialize"); call("CoUninitialize");
    try { call("OleUninitialize"); assert(false); } catch (int) {}
    auto p=call("CoTaskMemAlloc",{4});
    wr32(p,321);
    fail_alloc=true;
    assert(!call("CoTaskMemRealloc",{p,20}) && rd32(p)==321);
    assert(call("CreateStreamOnHGlobal",{0,1,200})==guest_ole::no_memory && blocks.empty());
    fail_alloc=false;
    auto q=call("CoTaskMemRealloc",{p,20});
    assert(q!=p && rd32(q)==321 && !live.contains(p));
    assert(!call("CoTaskMemRealloc",{q,0}));
    call("CoTaskMemFree",{call("CoTaskMemRealloc",{0,4})});
    call("CoTaskMemFree",{0});
    auto fixed=call("GlobalAlloc",{0,8});
    assert(call("GlobalSize",{fixed})==8);
    assert(call("CreateStreamOnHGlobal",{fixed,1,200})==guest_ole::invalid);
    assert(!call("GlobalFree",{fixed}));
    assert(!call("CreateStreamOnHGlobal",{0,1,200}));
    auto s=rd32(200);
    assert(!call("GetHGlobalFromStream",{s,204}));
    auto h=rd32(204);
    assert(call("GlobalFree",{h})==h && !call("GlobalSize",{h}));
    assert(call("CreateStreamOnHGlobal",{h,0,208})==guest_ole::invalid);
    assert(!call("OleRun",{s}));
    wr32(800,820); wr32(820,1); wr32(900,920); wr32(936,2); wr32(928,3);
    assert(call("OleRun",{800})==0x80004005 && releases==1);
    wr32(256,12); wr32(264,0xc0); wr32(268,0x46000000);
    assert(!stream(s,0,{256,208}) && rd32(208)==s);
    assert(stream(s,1)==3 && stream(s,2)==2 && stream(s,2)==1);
    wr32(280,0x12345678);
    assert(!stream(s,4,{280,4,300}) && rd32(300)==4);
    assert(!stream(s,5,{8,0,0,304}) && rd32(304)==8 && !rd32(308));
    auto old=call("GlobalLock",{h});
    assert(old && stream(s,4,{280,4,300})==guest_ole::lock_error && !rd32(300));
    call("GlobalUnlock",{h});
    fail_alloc=true;
    assert(stream(s,4,{280,4,0})==guest_ole::medium_full);
    assert(stream(s,13,{208})==guest_ole::no_memory && !rd32(208));
    fail_alloc=false;
    assert(!stream(s,4,{280,4,0}) && call("GlobalSize",{h})==12);
    assert(!stream(s,5,{-8u,~0u,2,0}) && !stream(s,13,{208}));
    auto clone=rd32(208);
    assert(stream(s,5,{-5u,~0u,1,0})==guest_ole::bad_seek);
    assert(stream(s,5,{0,0,3,0})==guest_ole::bad_seek);
    assert(stream(s,3,{GUEST_SIZE-1,4,0})==guest_ole::bad_pointer);
    assert(!stream(s,3,{0,0,0}));
    assert(stream(s,3,{400,16,300})==1 && rd32(300)==8 && !rd32(400) && rd32(404)==rd32(280));
    assert(!stream(s,8,{0}) && !stream(s,9));
    for (auto i:{10,11}) assert(stream(s,i,{0,0,1,0,0})==guest_ole::bad_seek);
    assert(!stream(s,12,{500,1}) && rd32(504)==2 && rd32(508)==12 && rd32(540)==2);
    assert(!stream(s,2) && call("GlobalSize",{h})==12);
    assert(call("GetHGlobalFromStream",{s,204})==guest_ole::invalid && !rd32(204));
    auto handle=call("GlobalAlloc",{2,4});
    assert(!call("CreateStreamOnHGlobal",{handle,0,212}));
    auto dest=rd32(212);
    assert(!stream(clone,7,{dest,0,1,600,608}) && rd32(600)==8 && rd32(608)==8);
    assert(!stream(clone,2) && !call("GlobalSize",{h}) && last==6);
    assert(stream(dest,6,{1,1})==guest_ole::medium_full);
    assert(!stream(dest,6,{12,0}) && !stream(dest,2));
    auto data=call("GlobalLock",{handle});
    assert(!rd32(data) && rd32(data+4)==rd32(280) && !rd32(data+8));
    call("GlobalUnlock",{handle});
    assert(!call("GlobalFree",{handle}));
    assert(methods.size()==14 && live.empty() && blocks.empty() && guest_ole::streams.empty());
}
