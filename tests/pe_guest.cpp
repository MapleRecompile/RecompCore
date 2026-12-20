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
static std::map<std::string,ImportShim> table;
void imports_register(const ImportShim *rows,size_t count){
    for(size_t i=0;i<count;i++)assert(table.emplace(rows[i].name,rows[i]).second);
}
int main(){
    #include "pe-fixture.inc"
    aux.base=dll;aux.size=4096;
    auto init=[](unsigned base){
        for(auto &row:image_words)wr32(base+row[0],row[1]);
    };
    init(exe);init(dll);
    auto call=[&](const char *api,std::initializer_list<unsigned> args,unsigned last=0){
        const auto &entry=table.at(api);
        assert(!std::strcmp(entry.dll,"kernel32.dll")&&entry.argc_stdcall==args.size());
        assert(std::count(std::begin(approved),std::end(approved),api)==1);
        X86 cpu{};
        for(unsigned i=1;i<8;i++)cpu.r[i]=0xa000+i;
        cpu.r[R_ESP]=1024;
        unsigned stack[6]={0x401234};
        std::copy(args.begin(),args.end(),stack+1);
        std::memcpy(arena+1024,stack,sizeof stack);
        error=0xabcd;
        entry.fn(&cpu);
        assert(error==(last?last:0xabcd));
        assert(!std::memcmp(arena+1024,stack,sizeof stack));
        for(unsigned i=1;i<8;i++)assert(cpu.r[i]==(i==R_ESP?1024:0xa000+i));
        return cpu.r[R_EAX];
    };
    const unsigned name=0x30000,type=name+48;
    auto text=[](unsigned p,const char *s,bool wide){
        do{if(wide)wr16(p,uint8_t(*s));else wr8(p,uint8_t(*s));p+=wide?2:1;}while(*s++);
    };
    for(bool wide:{false,true}){
        const char *api=wide?"FindResourceW":"FindResourceA";
        text(name,"#1",wide);text(type,"#16",wide);
        assert(call(api,{0,name,type})==exe+688);
        text(name,"\xc9map",wide);text(type,"src",wide);
        assert(call(api,{exe,name,type})==exe+656);
        assert(call("LoadResource",{0,exe+656})==exe+1024);
        assert(call("SizeofResource",{0,exe+656})==3);
        assert(call("LockResource",{exe+1024})==exe+1024);
        assert(!call(api,{0,1,3},1813));
        assert(!call(api,{0,9,16},1814));
        assert(!call(api,{0,GUEST_SIZE,16},87));
        text(name,"#65536",wide);assert(!call(api,{0,name,16},87));
    }
    assert(call("FindResourceExW",{0,16,1,1033})==exe+672);
    assert(call("FindResourceExW",{0,16,1,2057})==exe+688);
    assert(!call("FindResourceExW",{0,16,1,1041},1815));
    assert(!call("FindResourceA",{dll,1,16},126));
    aux.attached=true;
    assert(call("FindResourceA",{dll,1,16})==dll+688);
    assert(call("LoadResource",{dll,dll+688})==dll+1056);
    assert(call("SizeofResource",{dll,dll+688})==5);
    assert(call("LockResource",{dll+1056})==dll+1056);
    assert(!call("LoadResource",{dll,exe+688},1812));
    assert(!call("LoadResource",{dll,dll+689},1812));
    assert(!call("LockResource",{dll+1057},1812));
    aux.attached=false;
    assert(!call("LockResource",{dll+1056},1812));
    for(unsigned off:{60,148,264,268,524,528,532,588,636,672,676,704}){
        wr32(exe+off,UINT32_MAX);
        assert(!call("FindResourceA",{0,1,16},1812));
        init(exe);
    }
}
