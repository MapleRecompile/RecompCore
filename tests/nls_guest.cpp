// Exercise the actual registered guest functions with an isolated local calendar.
#include "nls.cpp"
#include <cassert>
#include <map>
alignas(16) static uint8_t arena[65536];
uint8_t *g_mem=arena;
uint32_t g_watch_len,g_watch_base,g_dirty_count;
RecompDirty g_dirty[RECOMP_DIRTY_SLOTS];
void recomp_watch_hit(uint32_t,uint32_t,uint64_t){assert(false);}
static unsigned error;
void set_last_error(uint32_t code){error=code;}
[[noreturn]] void s3_unsupported_arguments(X86*){std::abort();}
static bool fail_clock;
extern "C" int os_localtime(int64_t,std::tm *out){
    out->tm_year=124;out->tm_mon=1;out->tm_mday=29;
    out->tm_hour=13;out->tm_min=5;out->tm_sec=6;
    return fail_clock?-1:0;
}
static std::map<std::string,ImportShim> table;
void imports_register(const ImportShim *rows,size_t n){
    for(size_t i=0;i<n;++i) assert(table.emplace(rows[i].name,rows[i]).second);
}

int main(){
    static_assert(xp_locale==2057);
    s3_register_nls();
    constexpr uint32_t src=128,fmt=256,out=512;
    auto run=[&](bool date,unsigned locale,unsigned flags,unsigned input,unsigned picture,
                 unsigned dest,unsigned cap,unsigned last=0){
        auto &entry=table.at(date?"GetDateFormatA":"GetTimeFormatA");
        assert(entry.argc_stdcall==6 && !std::strcmp(entry.dll,"kernel32.dll"));
        X86 cpu{};
        for(unsigned i=1;i<8;i++) cpu.r[i]=0xabcd0000+i;
        cpu.r[R_ESP]=1024;
        const unsigned stack[]={0x401234,locale,flags,input,picture,dest,cap};
        std::memcpy(arena+1024,stack,sizeof stack);
        error=0xdead;
        entry.fn(&cpu);
        assert(error==(last?last:0xdead));
        assert(!std::memcmp(arena+1024,stack,sizeof stack));
        for(unsigned i=1;i<8;i++) assert(cpu.r[i]==(i==R_ESP?1024:0xabcd0000+i));
        return cpu.r[R_EAX];
    };
    auto check=[&](bool date,unsigned locale,unsigned flags,unsigned input,const char *picture,const char *expected){
        if(picture) std::strcpy(reinterpret_cast<char*>(arena+fmt),picture);
        auto p=picture?fmt:0;
        auto n=unsigned(std::strlen(expected)+1);
        assert(run(date,locale,flags,input,p,0,0)==n);
        std::memset(arena+out-1,0xcc,n+2);
        assert(!run(date,locale,flags,input,p,out,n-1,122));
        for(unsigned i=0;i<n;i++) assert(rd8(out+i)==0xcc);
        assert(run(date,locale,flags,input,p,out,n)==n);
        assert(!std::memcmp(arena+out,expected,n) && rd8(out-1)==0xcc && rd8(out+n)==0xcc);
    };
    check(true,0x400,0,0,nullptr,"29/02/2024");
    check(true,0x409,2,0,nullptr,"Thursday, February 29, 2024");
    check(false,0x800,0,0,nullptr,"13:05:06");
    check(false,0x409,2,0,nullptr,"1:05 PM");
    check(false,0x409,1,0,nullptr,"1 PM");
    check(false,0x409,12,0,nullptr,"13:05:06");
    fail_clock=true;
    assert(!run(true,0,0,0,0,out,64,87));
    wr16(src,2000);wr16(src+2,2);wr16(src+4,99);wr16(src+6,29);wr16(src+8,25);
    check(true,0x809,0,src,"ddd d MMM yy 'o''clock'","Tue 29 Feb 00 o'clock");
    check(true,0x809,0,src,"yyyy-MM-dd","2000-02-29");
    assert(!run(false,0,0,src,0,out,64,87));
    wr16(src,1900);wr16(src+8,0);
    assert(!run(true,0,0,src,0,out,64,87));
    check(false,0,0,src,"hh:mm:ss tt","12:00:00 AM");
    wr16(src+8,12);
    check(false,0,0,src,"h 'o''clock' t","12 o'clock P");
    for(bool date:{false,true}){
        assert(!run(date,0,0,GUEST_SIZE-15,0,out,64,87));
        assert(!run(date,0,0,src,GUEST_SIZE,out,64,87));
        assert(!run(date,0,0,src,0,out,~0u,87));
        assert(!run(date,0,0,src,fmt,fmt,64,87));
    }
    wr16(src,2024);
    assert(!run(true,0,3,src,0,out,64,1004));
    assert(!run(true,0,1,src,fmt,out,64,1004));
    assert(!run(false,0,16,src,0,out,64,1004));
    assert(!run(false,0,0,src,0,GUEST_SIZE-1,64,87));
    assert(!run(false,0x411,0,src,0,out,64,87));
}
