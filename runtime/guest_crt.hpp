#pragma once
#include <atomic>
#include <cstdint>
#include <cstring>
#include <string_view>

// Legacy x86 CRT imports. The default C locale treats bytes as individual
// characters. The application does not install custom termination callbacks.
namespace guest_crt {
using U=uint32_t;
// VC71 has one allocation failure hook per guest runtime. Never hold a
// lock over a callback: it may replace itself or leave via guest SEH.
static std::atomic<U> new_handler{0};
static void set_new_handler(X86 *c){
    set_eax(c,new_handler.exchange(arg(c,0)));
}
static void call_new_handler(X86 *c){
    const U fn=new_handler.load();
    const U size=arg(c,0);
    set_eax(c,fn && guest_call(c,fn,size)!=0);
}
static void divide(X86 *c){
    const int32_t a=arg(c,0),b=arg(c,1);
    if(!b||(a==INT32_MIN&&b==-1))s3_unsupported_arguments(c);
    // i386 div_t is returned as a pair in EDX:EAX.
    set_eax(c,U(a/b));
    c->r[R_EDX]=U(a%b);
}
static std::string_view bytes(X86 *c,U p){
    if(!p||!gm_valid(p,1))s3_unsupported_arguments(c);
    const auto *start=reinterpret_cast<const char*>(g_mem+p);
    const auto *end=static_cast<const char*>(std::memchr(start,0,GUEST_SIZE-p));
    if(!end)s3_unsupported_arguments(c);
    return {start,size_t(end-start)};
}
static void find_bytes(X86 *c){
    U p=arg(c,0);
    auto haystack=bytes(c,p),needle=bytes(c,arg(c,1));
    auto at=haystack.find(needle);
    set_eax(c,at==std::string_view::npos?0:p+U(at));
}
static void destroy_type(X86 *c){
    // i386 type_info holds the cached, heap-owned name after the vptr.
    // The decorated name starting at +8 is inline and must not be freed.
    U self=c->r[R_ECX];
    if(!self||!gm_valid(self,9))s3_unsupported_arguments(c);
    U cached=rd32(self+4);
    if(cached){
        if(!heap_free(cached))s3_unsupported_arguments(c);
        wr32(self+4,0);
    }
}
[[noreturn]] static void fatal(X86 *c){
    // Abort the guest without running normal exit callbacks or exiting the host.
    U target=imports_resolve("kernel32.dll","ExitProcess");
    if(target)guest_call(c,target,3u);
    s3_unsupported_arguments(c);
}
}
