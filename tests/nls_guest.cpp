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
    #include "nls-approved.inc"
    auto invoke=[&](const char *name,std::initializer_list<unsigned> args,unsigned last=0){

        const auto &entry=table.at(name);
        assert(entry.argc_stdcall==args.size());
        if(!std::strcmp(entry.dll,"shlwapi.dll"))assert(shell_allowed(name));
        else assert(!std::strcmp(entry.dll,"kernel32.dll")&&std::count(std::begin(approved),std::end(approved),name)==1);
        X86 cpu{};
        for(unsigned i=1;i<8;i++)cpu.r[i]=0xa000+i;
        cpu.r[R_ESP]=1024;
        unsigned stack[8]={0x401234};
        std::copy(args.begin(),args.end(),stack+1);
        std::memcpy(arena+1024,stack,sizeof stack);
        error=0xabcd;
        entry.fn(&cpu);
        assert(error==(last?last:0xabcd));
        assert(!std::memcmp(arena+1024,stack,sizeof stack));
        for(unsigned i=1;i<8;i++)assert(cpu.r[i]==(i==R_ESP?1024:0xa000+i));
        return cpu.r[R_EAX];
    };
    for(auto name:{"GetStringTypeA","GetStringTypeExA"}){
        for(unsigned i=0;i<256;++i)wr8(src+i,i);
        wr16(out-2,0xdead);
        assert(invoke(name,{0x809,1,src,256,out}));
        for(unsigned i=0;i<256;++i)assert(rd16(out+2*i)==cp1252_type1[i]);
        assert(rd16(out-2)==0xdead);
        assert(rd16(out+'A'*2)&1);
        assert(rd16(out+'a'*2)&2);
        assert(rd16(out+'5'*2)&4);
        wr8(src,0xe9);wr8(src+1,0);wr16(out+4,0xabcd);
        assert(invoke(name,{0x409,1,src,~0u,out}));
        assert((rd16(out)&2)&&rd16(out+2)==latin_type1[0]&&rd16(out+4)==0xabcd);
        assert(!invoke(name,{0,1,src,2,src+1},87));
        assert(!invoke(name,{0,1,src,~1u,out},87));
        assert(!invoke(name,{0,1,GUEST_SIZE-1,2,out},87));
        assert(!invoke(name,{0,1,src,2,GUEST_SIZE-3},87));
        assert(!invoke(name,{0,2,src,1,out},1004));
        assert(!invoke(name,{0x411,1,src,1,out},87));
    }
    std::memset(arena+out-1,0xcc,174);
    assert(!invoke("GetTimeZoneInformation",{out}));
    assert(rd8(out-1)==0xcc&&rd8(out+172)==0xcc);
    for(unsigned i=0;i<172;++i)assert(!rd8(out+i));
    assert(invoke("GetTimeZoneInformation",{GUEST_SIZE-171},87)==~0u);
    wr32(src,0x45678123);wr32(src+4,0x01dd1234);
    assert(invoke("FileTimeToLocalFileTime",{src,src+2}));
    assert(rd32(src+2)==0x45678123&&rd32(src+6)==0x01dd1234);
    assert(!invoke("FileTimeToLocalFileTime",{0,out},87));
    assert(!invoke("FileTimeToLocalFileTime",{src,GUEST_SIZE-7},87));
    {
        auto write=[](unsigned p,std::u16string_view s){
            for(auto ch:s){wr16(p,ch);p+=2;}
            wr16(p,0);
        };
        auto expect=[](unsigned p,std::u16string_view s){
            for(auto ch:s){assert(rd16(p)==ch);p+=2;}
            assert(!rd16(p));
        };
        write(src,u"c:\\one\\..\\two\\.\\Ω");
        assert(invoke("PathCanonicalizeW",{out,src}));
        expect(out,u"c:\\two\\Ω");
        assert(invoke("PathGetDriveNumberW",{out})==2);
        invoke("PathStripPathW",{out});expect(out,u"Ω");
        write(src,u"\\\\server\\share\\..\\x");
        assert(invoke("PathCanonicalizeW",{src,src}));
        expect(src,u"\\\\server\\share\\x");
        assert(invoke("PathGetDriveNumberW",{src})==~0u);
        write(src,u"  Z:\\a\\  ");
        invoke("PathRemoveBlanksW",{src});expect(src,u"Z:\\a\\");
        assert(invoke("PathGetDriveNumberW",{src})==25);
        assert(invoke("PathRemoveBackslashW",{src})==src+8);
        expect(src,u"Z:\\a");
        assert(invoke("PathRemoveBackslashW",{src})==src+6);
        write(src,u"C:\\");
        assert(invoke("PathRemoveBackslashW",{src})==src+4);
        expect(src,u"C:\\");
        assert(!invoke("PathCanonicalizeW",{GUEST_SIZE-3,src},87));
        write(src,u"    ");
        invoke("PathRemoveBlanksW",{src});expect(src,u"");
        assert(invoke("PathRemoveBackslashW",{src})==src);
        assert(invoke("PathGetDriveNumberW",{0})==~0u);
        assert(!invoke("PathRemoveBackslashW",{0},87));
        write(src,u"\\\\server\\share");
        assert(invoke("PathRemoveBackslashW",{src})==src+26);
        expect(src,u"\\\\server\\share");
        write(src,u"C:\\..\\..\\data\\");
        assert(invoke("PathCanonicalizeW",{out,src}));
        expect(out,u"C:\\data\\");
        write(2048,std::u16string(259,u'x'));
        wr16(4096+520,0xaabb);
        assert(invoke("PathCanonicalizeW",{4096,2048}));
        expect(4096,std::u16string(259,u'x'));
        assert(rd16(4096+520)==0xaabb);
        write(2048,std::u16string(260,u'x'));
        assert(!invoke("PathCanonicalizeW",{out,2048},87));
        for(auto s:{u"  -42abc",u"0xFFFFFFd6",u"4294967254"}){
            write(src,s);
            assert(invoke("StrToIntExW",{src,1,out})&&rd32(out)==~41u);
        }
        write(src,u"\t+123xyz");
        assert(invoke("StrToIntExW",{src,0,out})&&rd32(out)==123);
        write(src,u"0x");
        assert(!invoke("StrToIntExW",{src,1,out})&&rd32(out)==123);
        assert(!invoke("StrToIntExW",{src,0,GUEST_SIZE-3}));
    }
    assert(invoke("GetUserDefaultLCID",{})==0x809);
    assert(invoke("GetThreadLocale",{})==0x809);
    assert(invoke("GetOEMCP",{})==850);
    assert(invoke("GetConsoleCP",{})==850 && invoke("GetConsoleOutputCP",{})==850);
    assert(invoke("IsValidLocale",{0x809,1})&&invoke("IsValidLocale",{0x409,2}));
    assert(!invoke("IsValidLocale",{0x411,2})&&!invoke("IsValidLocale",{0x809,4}));
    for(bool wide:{false,true}){
        const char *info=wide?"GetLocaleInfoW":"GetLocaleInfoA";
        const unsigned unit=wide?2:1;
        for(auto &row:recompcore::nls::locale_fields)for(unsigned locale:{0x409u,0x809u}){
            auto text=locale==0x409?row.us:row.gb;
            unsigned need=std::strlen(text)+1;
            assert(invoke(info,{locale,row.id,0,0})==need);
            std::memset(arena+out-1,0xcc,need*unit+2);
            if(need>1)assert(!invoke(info,{locale,row.id,out,need-1},122));
            for(unsigned i=0;i<need*unit;i++)assert(rd8(out+i)==0xcc);
            assert(invoke(info,{locale,row.id|0x80000000u,out,need})==need);
            for(unsigned i=0;i<need;i++)
                assert((wide?rd16(out+2*i):rd8(out+i))==uint8_t(text[i]));
            assert(rd8(out-1)==0xcc&&rd8(out+unit*need)==0xcc);
            if(row.radix){
                auto type=row.id|0x20000000u;
                assert(invoke(info,{locale,type,0,0})==4/unit);
                assert(!invoke(info,{locale,type,out,4/unit-1},122));
                assert(invoke(info,{locale,type,out,4/unit})==4/unit);
                assert(rd32(out)==std::strtoul(text,nullptr,row.radix));
            }
        }
        assert(invoke(info,{0x400,0x14,out,2})==2&&rd8(out)==0xa3);
        assert(invoke(info,{0x800,0x20000001,out,4})==4/unit&&rd32(out)==0x809);
        assert(!invoke(info,{0x411,1,out,10},87));
        assert(!invoke(info,{0,0x2000000e,out,4},1004));
        assert(!invoke(info,{0,0x1234,out,4},1004));
        assert(!invoke(info,{0,1,GUEST_SIZE-1,8},87));
        const char *cmp=wide?"CompareStringW":"CompareStringA";
        auto store=[&](unsigned p,unsigned ch){if(wide)wr16(p,ch);else wr8(p,ch);};
        for(auto base:{src,fmt}){
            store(base,base==src?'a':'A');store(base+unit,0);
            store(base+2*unit,base==src?'B':'C');
        }
        assert(invoke(cmp,{0,0,src,~0u,fmt,~0u})==1);
        assert(invoke(cmp,{0,1,src,~0u,fmt,~0u})==2);
        assert(invoke(cmp,{0,1,fmt,3,src,3})==3);
        assert(invoke(cmp,{0,1,src,0,fmt,0})==2);
        assert(!invoke(cmp,{0,0,0,1,fmt,1},87));
        assert(!invoke(cmp,{0,0,GUEST_SIZE-1,3,fmt,1},87));
        assert(!invoke(cmp,{0,8,src,1,fmt,1},1004));
        store(src,0xc9);store(fmt,0xe9);
        assert(invoke(cmp,{0x409,1,src,1,fmt,1})==2);
        if(wide){
            store(src,0x141);store(fmt,0x241);
            assert(invoke(cmp,{0,0,src,1,fmt,1})==1);
        }
    }
    wr8(src,0xc9);wr8(src+1,'B');wr8(src+2,0);
    assert(invoke("LCMapStringA",{0,256,src,~0u,0,0})==3);
    assert(!invoke("LCMapStringA",{0,256,src,~0u,out,2},122));
    assert(!invoke("LCMapStringA",{0,256,src,~0u,src+1,3},87));
    assert(!invoke("LCMapStringA",{0,768,src,~0u,out,3},1004));
    assert(invoke("LCMapStringA",{0,256,src,~0u,out,3})==3);
    assert(rd8(out)==0xe9&&rd8(out+1)=='b'&&!rd8(out+2));
    assert(invoke("LCMapStringA",{0,512,out,2,out,2})==2);
    assert(rd8(out)==0xc9&&rd8(out+1)=='B');
    std::memset(arena,0,sizeof arena);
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
