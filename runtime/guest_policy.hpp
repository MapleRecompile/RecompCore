#pragma once
#include <algorithm>
#include <cstdint>
#include <cstring>
#include <mutex>
#include <set>
#include <string>
#include <string_view>
#include <vector>

// Absolute i386 structures only. No host identity, token or OS ACL is used.
namespace guest_policy {
using U=uint32_t;
static bool span(U p,U n){return p && gm_valid(p,n);}
static void fail(X86 *c,U error,U value=0){set_last_error(error);set_eax(c,value);}
static U sid_size(U sid){
    if(!span(sid,8)||rd8(sid)!=1||rd8(sid+1)>15)return 0;
    U n=8+4*rd8(sid+1);
    return span(sid,n)?n:0;
}
static void allocate_sid(X86 *c){
    const U authority=arg(c,0),count=arg(c,1),out=arg(c,10);
    if(!span(authority,6)||!span(out,4)||count>8)return fail(c,87);
    U p=heap_alloc(8+4*count,true);
    if(!p)return fail(c,8);
    wr8(p,1);wr8(p+1,count);
    std::memmove(g_mem+p+2,g_mem+authority,6);
    for(U i=0;i<count;i++)wr32(p+8+4*i,arg(c,i+2));
    wr32(out,p);set_eax(c,1);
}
static void free_sid(X86 *c){
    U p=arg(c,0),size=sid_size(p);
    if(!size||heap_size(p)!=size||!heap_free(p))return fail(c,1337,p);
    set_eax(c,0);
}
static void init_descriptor(X86 *c){
    const U p=arg(c,0);
    if(arg(c,1)!=1)return fail(c,1305);
    if(!span(p,20))return fail(c,87);
    std::memset(g_mem+p,0,20);wr8(p,1);set_eax(c,1);
}
static bool absolute(U p){
    return span(p,20)&&rd8(p)==1&&!(rd16(p+2)&0x8000);
}
static bool acl_valid(U p){
    if(!span(p,8)||(rd8(p)!=2&&rd8(p)!=4))return false;
    const U bytes=rd16(p+2),count=rd16(p+4);
    if(bytes<8||bytes%4||!span(p,bytes))return false;
    U off=8;
    for(U i=0;i<count;i++){
        if(off+4>bytes)return false;
        U n=rd16(p+off+2);
        if(n<4||n%4||n>bytes-off)return false;
        off+=n;
    }
    return true;
}
static void set_acl(X86 *c,bool system){
    const U p=arg(c,0),acl=arg(c,2),bit=system?16:4;
    if(!absolute(p))return fail(c,1338);
    const bool present=arg(c,1)!=0;
    if(present&&acl&&!acl_valid(acl))return fail(c,1336);
    U control=rd16(p+2)&~(bit*3);
    if(present)control|=bit|(arg(c,3)?bit*2:0);
    wr32(p+(system?12:16),present?acl:0);wr16(p+2,control);set_eax(c,1);
}
static void set_sacl(X86 *c){set_acl(c,true);}
static void set_dacl(X86 *c){set_acl(c,false);}
static void get_sacl(X86 *c){
    const U p=arg(c,0),present=arg(c,1),out=arg(c,2),def=arg(c,3);
    if(!absolute(p))return fail(c,1338);
    if(!span(present,4)||!span(out,4)||!span(def,4))return fail(c,87);
    const U control=rd16(p+2),acl=rd32(p+12);
    wr32(present,!!(control&16));
    if(control&16){wr32(out,acl);wr32(def,!!(control&32));}
    set_eax(c,1);
}
// New ACLs, explicit SID trustees only. Deny ACEs precede allows. Audit
// entries use the system ACL and cannot be mixed with access entries.
static void entries(X86 *c){
    const U count=arg(c,0),in=arg(c,1),out=arg(c,3);
    if(!span(out,4)||!count||count>1024||!span(in,32*count))return set_eax(c,87);
    if(arg(c,2))return set_eax(c,50);
    struct Entry {U sid,size,mask,type,flags;};
    std::vector<Entry> list;
    U bytes=8;
    for(U i=0;i<count;i++){
        const U e=in+i*32,mode=rd32(e+4),sid=rd32(e+28),length=sid_size(sid);
        if(rd32(e+12)||rd32(e+16)||rd32(e+20)||rd32(e+8)&~15u)return set_eax(c,50);
        if(!length)return set_eax(c,1337);
        if(mode!=1&&mode!=3&&mode!=5&&mode!=6)return set_eax(c,50);
        const U type=mode==1?0:mode==3?1:2;
        if(i&&((type==2)!=(list.front().type==2)))return set_eax(c,87);
        bytes+=8+length;
        if(bytes>65535)return set_eax(c,1336);
        list.push_back({sid,length,rd32(e),type,rd32(e+8)|(mode==5?64u:mode==6?128u:0u)});
    }
    U p=heap_alloc(bytes,true);
    if(!p)return set_eax(c,8);
    wr8(p,2);wr16(p+2,bytes);wr16(p+4,count);
    U cursor=p+8;
    for(U kind:{1u,0u,2u})for(const auto &e:list){
        if(e.type!=kind)continue;
        wr8(cursor,e.type);wr8(cursor+1,e.flags);wr16(cursor+2,8+e.size);
        wr32(cursor+4,e.mask);std::memcpy(g_mem+cursor+8,g_mem+e.sid,e.size);
        cursor+=8+e.size;
    }
    wr32(out,p);set_eax(c,0);
}
static void lookup(X86 *c){
    const U system=arg(c,0),name=arg(c,1),out=arg(c,2);
    if(!span(out,8)||!name||(system&&!span(system,1)))return fail(c,998);
    if(system&&rd8(system))return fail(c,1722);
    std::string key;
    for(U i=0;i<128;i++){
        if(!span(name,i+1))return fail(c,998);
        U ch=rd8(name+i);
        if(!ch)break;
        key+=char(ch>='A'&&ch<='Z'?ch+32:ch);
    }
    static constexpr std::pair<std::string_view,U> ids[]={
        {"sedebugprivilege",20},{"seincreasequotaprivilege",5},{"sebackupprivilege",17},
        {"serestoreprivilege",18},{"seshutdownprivilege",19},{"sesystemtimeprivilege",12},
        {"seincreasebasepriorityprivilege",14}};
    for(auto [label,id]:ids)if(label==key){wr32(out,id);wr32(out+4,0);return set_eax(c,1);}
    fail(c,1313);
}
static void adjust(X86 *c){
    U result=guest_tokens.adjust(arg(c,0),arg(c,1),arg(c,2),arg(c,3),arg(c,4),arg(c,5));
    set_last_error(result);
    set_eax(c,result==0||result==1300);
}
static void snapshot_entry(X86 *c,U size){
    // The kit denies CreateToolhelp32Snapshot. Do not enumerate the host.
    const U p=arg(c,1);
    if(arg(c,0)==UINT32_MAX||!arg(c,0))return fail(c,6);
    if(!span(p,4)||rd32(p)<size||!span(p,size))return fail(c,24);
    fail(c,6);
}
static void process_entry(X86 *c){snapshot_entry(c,296);}
static void thread_entry(X86 *c){snapshot_entry(c,28);}
static void create_wide(X86 *c){
    const U startup=arg(c,8),result=arg(c,9);
    if(!span(startup,68)||!span(result,16))return fail(c,998);
    if(rd32(startup)<68||(!arg(c,0)&&!arg(c,1)))return fail(c,87);
    std::memset(g_mem+result,0,16);
    fail(c,5);
}
static void execute(X86 *c){
    const U p=arg(c,0);
    if(!span(p,1)||!rd8(p))return fail(c,2,2);
    fail(c,5,5);
}
static void locales(X86 *c){
    const U fn=arg(c,0),flags=arg(c,1);
    if(!fn)return fail(c,87);
    if(flags!=1&&flags!=2)return fail(c,1004);
    const U p=heap_alloc(9,false);
    if(!p)return fail(c,8);
    struct Release {U p;~Release(){heap_free(p);}} release{p};
    for(auto name:{"00000409","00000809"}){
        std::memcpy(g_mem+p,name,9);
        if(!guest_call(c,fn,p))break;
    }
    set_eax(c,1);
}
static void message_w(X86 *c){
    const U flags=arg(c,0),id=arg(c,2),lang=arg(c,3),out=arg(c,4),cap=arg(c,5);
    if((flags&~0x1300u)||!(flags&0x1000)||arg(c,1)||arg(c,6)||!out)return fail(c,87);
    if(lang&&lang!=0x400&&lang!=0x409&&lang!=0x809)return fail(c,1815);
    const char *message=nullptr;
    switch(id){
    case 2:message="The system cannot find the file specified.\r\n";break;
    case 5:message="Access is denied.\r\n";break;
    case 6:message="The handle is invalid.\r\n";break;
    case 87:message="The parameter is incorrect.\r\n";break;
    default:return fail(c,317);
    }
    const U length=std::strlen(message),need=length+1;
    U p=out;
    if(flags&0x100){
        if(!span(out,4)||cap>GUEST_SIZE/2)return fail(c,87);
        p=heap_alloc(std::max(cap,need)*2,true);
        if(!p)return fail(c,8);
        wr32(out,p);
    }else{
        if(cap<need)return fail(c,122);
        if(!span(out,need*2))return fail(c,998);
    }
    for(U i=0;i<need;i++)wr16(p+2*i,message[i]);
    set_eax(c,length);
}
}

// No host sockets. IPv4 addresses arrive in network byte order on i386.
// The guest loopback route exists independently of physical adapter enumeration.
namespace guest_policy {
struct EchoState {
    std::mutex mutex;
    std::set<U> open;
    U next=0x5c000000;
    void reset(){
        std::lock_guard guard(mutex);
        open.clear();
        next=0x5c000000;
    }
};
static EchoState echo;
static bool loopback(U address){return (address&255)==127;}
static void best_interface(X86 *c){
    const U out=arg(c,1);
    if(!span(out,4))return set_eax(c,87);
    if(!loopback(arg(c,0)))return set_eax(c,1231);
    wr32(out,1);
    set_eax(c,0);
}
static void echo_create(X86 *c){
    std::lock_guard guard(echo.mutex);
    if(echo.next==0x5d000000||echo.open.size()>=256)return fail(c,8,UINT32_MAX);
    echo.open.insert(echo.next);
    set_eax(c,echo.next++);
}
static void echo_close(X86 *c){
    std::lock_guard guard(echo.mutex);
    if(!echo.open.erase(arg(c,0)))return fail(c,6);
    set_eax(c,1);
}
static void echo_send(X86 *c){
    const U address=arg(c,1),src=arg(c,2),n=arg(c,3),options=arg(c,4),out=arg(c,5),cap=arg(c,6);
    std::lock_guard guard(echo.mutex);
    if(!echo.open.count(arg(c,0)))return fail(c,6);
    if(!loopback(address))return fail(c,11002);
    if(n>65500||(n&&!span(src,n))||!span(out,cap))return fail(c,87);
    if(cap<28+n+8)return fail(c,11001);
    if(options&&(!span(options,8)||rd8(options+3)))return fail(c,11007);
    if(n)std::memmove(g_mem+out+28,g_mem+src,n);
    std::memset(g_mem+out,0,28);
    wr32(out,address);wr16(out+12,n);wr32(out+16,n?out+28:0);
    wr8(out+20,128);
    set_eax(c,1);
}
}
