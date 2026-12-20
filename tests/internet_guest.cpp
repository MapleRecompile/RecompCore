#define GUEST_SIZE 1048576u
#include "imports.h"
#include <cassert>
#include <string_view>
#include <set>

alignas(16) static uint8_t arena[GUEST_SIZE];
uint8_t *g_mem=arena;
uint32_t g_watch_len,g_watch_base,g_dirty_count;
RecompDirty g_dirty[RECOMP_DIRTY_SLOTS];
void recomp_watch_hit(uint32_t,uint32_t,uint64_t){assert(false);}
using U=uint32_t;
static U last;
void set_last_error(U code){last=code;}
#include "offline_internet.hpp"

static std::map<std::string,ImportShim> table;
static std::set<std::string> seen;
static bool continue_startup;
#include "internet-policy.inc"
void imports_register(const ImportShim *rows,size_t count){
    for(size_t i=0;i<count;i++){
        auto e=rows[i];
        assert(allowed(std::string(e.dll)+"!"+e.name));
        assert(e.fn&&table.emplace(e.name,e).second);
    }
}
static void install(bool continue_startup){
#include "internet-table.inc"
}
static U call(std::string api,std::initializer_list<U> args,U error=0){
    auto e=table.at(api);
    assert(e.argc_stdcall==args.size());
    seen.insert(api);
    X86 cpu{};
    cpu.r[R_ESP]=64;wr32(64,0x401000);
    U pos=68;
    for(auto a:args){wr32(pos,a);pos+=4;}
    wr32(pos,0xcafefeed);
    for(auto i:{3,5,6,7})cpu.r[i]=0xabc0+i;
    last=0;
    e.fn(&cpu);
    assert(last==error);
    assert(cpu.r[R_ESP]==64&&rd32(64)==0x401000&&rd32(pos)==0xcafefeed);
    for(auto i:{3,5,6,7})assert(cpu.r[i]==0xabc0+i);
    return cpu.r[R_EAX];
}
static U text(U p,std::string s,bool wide=false){
    for(size_t i=0;i<=s.size();i++){
        if(wide)wr16(p+i*2,s[i]);
        else wr8(p+i,s[i]);
    }
    return p;
}
int main(){
    install(false);assert(table.empty());
    continue_startup=true;
    install(true);assert(table.size()==24&&!allowed("wininet.dll!Other"));
    continue_startup=false;
    for(auto &[name,e]:table)assert(!allowed("WININET.dll!"+name));
    continue_startup=true;
    constexpr U a=256,b=384,c=512,p=640,n=768,k=784,bad=GUEST_SIZE-1,all=0xffffffff;
    using offline_internet::publish;
    auto close=[](U id){return call("InternetCloseHandle",{id});};
    auto read=[&](U id,U len){return call("InternetReadFile",{id,p,len,n});};
    for(bool wide:{false,true}){
        std::string ext=wide?"W":"A";
        assert(!call("InternetOpen"+ext,{0,0,0,0,0x10000000},50));
        U session=call("InternetOpen"+ext,{text(a,"client",wide),1,0,0,0});
        assert(session);
        assert(!call("InternetSetStatusCallbackA",{session,123}));
        assert(call("InternetSetStatusCallbackA",{session,0})==123);
        U conn=call("InternetConnect"+ext,{session,text(a,"offline.test",wide),80,0,0,3,0,0});
        assert(conn);
        U req=call("HttpOpenRequest"+ext,{conn,0,text(b,"/index",wide),0,0,0,0,0});
        assert(req);
        assert(!call("InternetReadFile",{req,p,1,n},12019)&&!rd32(n));
        offline_internet::resources.clear();
        assert(!call("HttpSendRequest"+ext,{req,0,0,0,0},12029));
        assert(publish("GET","http://offline.test/index",{std::string("a\0bc",4),{}}));
        if(!wide){
            assert(call("HttpAddRequestHeadersA",{req,text(c,"Accept: */*"),all,0x20000000}));
            assert(!call("HttpAddRequestHeadersA",{req,c,9000,0},87));
        }
        assert(call("HttpSendRequest"+ext,{req,0,0,0,0}));
        wr32(n,0);wr32(k,0);
        assert(!call("HttpQueryInfoW",{req,19,0,n,k},122)&&rd32(n)==8);
        assert(call("HttpQueryInfoW",{req,19,p,n,k})&&rd32(n)==6&&rd32(k)==1);
        assert(rd16(p)=='2'&&rd16(p+2)=='0'&&rd16(p+4)=='0'&&!rd16(p+6));
        assert(!call("HttpQueryInfoW",{req,19,p,n,k},12150));
        assert(call("HttpQueryInfoW",{req,0x20000005,p,n,0})&&rd32(p)==4&&rd32(n)==4);
        assert(call("InternetQueryDataAvailable",{req,n,0,0})&&rd32(n)==4);
        assert(!call("InternetReadFile",{req,bad,2,n},998)&&!rd32(n));
        assert(read(req,2)&&rd32(n)==2&&rd16(p)=='a');
        assert(read(req,8)&&rd32(n)==2&&rd16(p)==0x6362);
        assert(read(req,8)&&rd32(n)==0);
        assert(call("InternetSetFilePointer",{req,all,0,2,0})==3&&read(req,1)&&rd8(p)=='c');
        assert(call("InternetSetFilePointer",{req,all,0,0,0},131)==all);
        assert(close(session));
        assert(!call("InternetCloseHandle",{req},6));
        assert(!call("InternetQueryDataAvailable",{req,n,0,0},12019));
    }
    U session=call("InternetOpenW",{0,0,0,0,0});
    U conn=call("InternetConnectW",{session,text(a,"offline.test",true),443,0,0,3,0,0});
    U req=call("HttpOpenRequestW",{conn,text(b,"POST",true),text(c,"/data",true),0,0,0,0x800000,0});
    assert(publish("POST","https://offline.test/data",{"OK","ABC"}));
    memset(g_mem+b,0,40);wr32(b,40);wr32(b+20,text(a,"ABC"));wr32(b+24,1);wr32(b+28,3);
    assert(call("HttpSendRequestExW",{req,b,0,0,0}));
    assert(!call("HttpEndRequestW",{req,0,0,0},12019));
    assert(!call("InternetWriteFile",{req,a,3,n},87)&&!rd32(n));
    assert(call("InternetWriteFile",{req,a+1,2,n})&&rd32(n)==2);
    assert(call("HttpEndRequestW",{req,0,0,0})&&read(req,4)&&rd16(p)==0x4b4f);
    assert(!call("InternetWriteFile",{req,a,1,n},12019));
    assert(!call("InternetOpenUrlW",{session,text(a,"http://missing.test/",true),0,0,0,0},12029));
    U url=call("InternetOpenUrlW",{session,text(a,"http://offline.test/index",true),0,0,0,0});
    assert(url&&read(url,10)&&rd32(n)==4);
    assert(!call("InternetSetCookieW",{a,0,0},12162));
    assert(!call("InternetSetCookieW",{bad,0,0},12005));
    wr32(n,0);
    assert(!call("InternetGetLastResponseInfoW",{k,0,n},122)&&rd32(n)==1);
    assert(call("InternetGetLastResponseInfoW",{k,p,n})&&!rd32(k)&&!rd16(p)&&!rd32(n));
    U ftp=call("InternetConnectA",{session,text(a,"offline.test"),21,0,0,1,0,0});
    assert(!call("FtpGetFileA",{ftp,text(b,"entry"),text(c,"local"),1,0,2,0},5));
    assert(!call("FtpGetFileA",{ftp,b,0,1,0,2,0},87));
    assert(!call("FtpOpenFileA",{ftp,b,0x80000000,2,0},12029));
    assert(publish("GET","ftp://offline.test/entry",{"abc",{}}));
    U f=call("FtpOpenFileA",{ftp,b,0x80000000,2,0});
    assert(call("FtpGetFileSize",{f,n})==3&&!rd32(n));
    assert(read(f,5)&&rd32(n)==3&&!memcmp(g_mem+p,"abc",3));
    assert(close(f)&&call("FtpGetFileSize",{f,n},12018)==all);
    assert(close(session)&&offline_internet::handles.empty());
    assert(seen.size()==table.size());
}
