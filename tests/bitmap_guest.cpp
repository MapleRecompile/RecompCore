// Synthetic PE32 images, real guest wrappers and startup registrations.
#define GUEST_SIZE 0x40000u
#include "imports.h"
#include "loader.h"
#include "win32.h"
#include "pe_resources.hpp"
#include <cassert>
#include <map>

alignas(16) static uint8_t arena[GUEST_SIZE];
uint8_t *g_mem=arena;
uint32_t g_watch_len,g_watch_base,g_dirty_count;
RecompDirty g_dirty[RECOMP_DIRTY_SLOTS];
void recomp_watch_hit(uint32_t,uint32_t,uint64_t){assert(false);}
static unsigned error;
void set_last_error(uint32_t code){error=code;}
constexpr unsigned exe=0x10000,dll=0x20000;
uint32_t loader_image_base(){return exe;}
uint32_t loader_image_size(){return 4096;}
static LoaderModule aux;
const LoaderModule *loader_module_containing(uint32_t p){
    return p>=dll&&p<dll+4096?&aux:nullptr;
}
#include "guest_bitmap.hpp"
#include "gdi32_internal.h"
#include "user32_internal.h"
#include "memory.h"
#include <climits>
#include <set>
#include <string_view>
#include <cmath>
using U=uint32_t;

namespace user32 {
std::map<U,Window> &windows(){static std::map<U,Window> w;return w;}
Window *find_window(U h){return windows().contains(h)?&windows().at(h):nullptr;}
void client_origin(U,int32_t*,int32_t*){assert(false);}
}
static std::set<U> live;
static bool exhaust;
U heap_alloc(U n,bool zero,U align){
    static U cursor=4096;
    if(exhaust)return 0;
    U p=(cursor+align-1)&~(align-1);
    assert(p+n<exe&&live.insert(p).second);
    cursor=p+n;
    if(zero)memset(g_mem+p,0,n);
    return p;
}
bool heap_free(U p){assert(live.erase(p)==1);return true;}
static const char *recomp_env(const char*){return nullptr;}
std::vector<U> win32_return_chain(U,size_t){return {};}
static U ddraw_gdi_begin_primary(){assert(false);return 0;}
static void ddraw_gdi_end_primary(U){assert(false);}
#undef LOGW
#define LOGW(...) ((void)0)
#include "bitmap-bodies.inc"
static bool continue_startup;
#include "guest-policy.inc"
static std::map<std::string,ImportShim> table;
void imports_register(const ImportShim *rows,size_t count){
    for(size_t i=0;i<count;i++){
        auto e=rows[i];
        assert(allowed(std::string(e.dll)+"!"+e.name));
        assert(table.emplace(e.name,e).second);
    }
}
static void install(){
#include "guest-table.inc"
}
static U run(void (*fn)(X86*),std::initializer_list<U> args,U expected=0){
    X86 cpu{};
    cpu.r[R_ESP]=64;wr32(64,0x401000);
    for(int i:{3,5,6,7})cpu.r[i]=0xabc0+i;
    U top=68;
    for(U a:args){wr32(top,a);top+=4;}
    wr32(top,0xcafefeed);error=0;
    fn(&cpu);
    assert(cpu.r[R_ESP]==64&&rd32(64)==0x401000&&rd32(top)==0xcafefeed&&error==expected);
    for(int i:{3,5,6,7})assert(cpu.r[i]==0xabc0u+i);
    return cpu.r[R_EAX];
}
static U call(const char *name,std::initializer_list<U> args,U expected=0){
    auto e=table.at(name);assert(e.argc_stdcall==args.size());
    return run(e.fn,args,expected);
}
int main(){
    install();assert(table.empty()&&!allowed("user32.dll!LoadBitmapA"));
    continue_startup=true;install();
    imports_register(&stock,1);imports_register(&copy_bits,1);
    assert(table.size()==3);
    for(U base:{exe,dll}){
        for(auto &item:image_words)wr32(base+item[0],item[1]);
        wr32(base+536,2);wr32(base+692,56);
        U p=base+1056;
        wr32(p,40);wr32(p+4,2);wr32(p+8,2);wr16(p+12,1);wr16(p+14,32);
        wr32(p+40,0x000000ff);wr32(p+44,0x00ffffff);
        wr32(p+48,0x00ff0000);wr32(p+52,0x0000ff00);
    }
    aux.base=dll;aux.size=4096;
    assert(!call("LoadBitmapA",{dll,1},126));
    aux.attached=true;
    assert(!call("LoadBitmapA",{0,1},1814));
    assert(!call("LoadBitmapA",{exe,7},1814));
    wr32(dll+692,41);assert(!call("LoadBitmapA",{dll,1},13));wr32(dll+692,56);
    exhaust=true;assert(!call("LoadBitmapA",{exe,1},8));exhaust=false;
    strcpy((char*)g_mem+0x30000,"#1");
    U bitmap=call("LoadBitmapA",{exe,1}),target=call("LoadBitmapA",{dll,0x30000});
    assert(bitmap&&target&&bitmap!=target);
    wr32(exe+580,1);wr32(exe+584,0x80000000u+208);
    wr16(exe+722,'B');wr16(exe+724,'i');wr16(exe+726,'t');wr16(exe+728,'s');
    strcpy((char*)g_mem+0x30000,"bITS");
    U named=call("LoadBitmapA",{exe,0x30000});
    assert(named&&named!=bitmap&&run(g_DeleteObject,{named}));
    assert(!call("LoadBitmapA",{exe,1},1814));
    U src=run(g_CreateCompatibleDC,{0}),dst=run(g_CreateCompatibleDC,{0});
    assert(run(g_SelectObject,{src,bitmap})&&run(g_SelectObject,{dst,target}));
    auto pixel=[](U h,U x,U y){U p=0;assert(read_pixel(h,x,y,&p));return p;};
    assert(pixel(src,0,0)==0xffff0000&&pixel(src,1,0)==0xff00ff00&&pixel(src,0,1)==0xff0000ff);
    U white=call("GetStockObject",{0}),black=call("GetStockObject",{4}),pen=call("GetStockObject",{7});
    assert(white&&black&&white!=black&&pen&&objects().at(pen).kind==Object::Pen);
    assert(!call("GetStockObject",{20})&&!call("GetStockObject",{UINT32_MAX}));
    run(g_SelectObject,{dst,black});
    assert(call("BitBlt",{dst,0,0,2,2,src,0,0,0xf00021}));
    assert(pixel(dst,0,0)==0xff000000&&pixel(dst,1,1)==0xff000000);
    assert(call("BitBlt",{dst,1,1,2,2,src,0,0,0xcc0020}));
    assert(pixel(dst,1,1)==0xffff0000&&pixel(dst,0,0)==0xff000000);
    assert(call("BitBlt",{dst,0,0,2,2,src,0,0,0xcc0020}));
    assert(call("BitBlt",{dst,1,0,1,2,dst,0,0,0xcc0020}));
    assert(pixel(dst,1,0)==0xffff0000&&pixel(dst,1,1)==0xff0000ff);
    assert(call("BitBlt",{dst,1,0,1,1,src,0,0,0x660046}));
    assert(pixel(dst,1,0)==0xff000000&&pixel(src,0,0)==0xffff0000);
    assert(!call("BitBlt",{dst,0,0,0,2,src,0,0,0xcc0020}));
    assert(!call("BitBlt",{dst,0,0,2,2,0,0,0,0xcc0020}));
    assert(run(g_DeleteObject,{black})&&call("GetStockObject",{4})==black&&objects().contains(black));
    assert(run(g_DeleteObject,{bitmap})&&run(g_DeleteObject,{target})&&live.empty());
    assert(run(g_DeleteDC,{src})&&run(g_DeleteDC,{dst}));
}
