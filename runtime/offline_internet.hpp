#pragma once
#include <algorithm>
#include <cstdint>
#include <cstring>
#include <map>
#include <mutex>
#include <string>
#include <utility>

// Synchronous WinINet on explicit, process-local resources. Never resolve
// hostnames, read host files, send requests, or retain login information.
namespace offline_internet {
using U=uint32_t;
enum class Kind { session,http,ftp,request,file };
struct Handle {
    Kind kind;
    U parent=0, callback=0, position=0, expected=0;
    bool sending=false, ready=false;
    std::string url, method, headers, upload, bytes;
};
struct Response { std::string body, upload; };
static std::mutex lock;
static std::map<U,Handle> handles;
static std::map<std::pair<std::string,std::string>,Response> resources;
static U next_id=0x5b000000;
static constexpr U maximum=1024*1024, invalid=0xffffffff;
static void reset(){
    std::lock_guard guard(lock);
    handles.clear();
    resources.clear();
    next_id=0x5b000000;
}
static bool span(U p,U n){ return p&&gm_valid(p,n); }
// Only the embedding runtime may provide responses. Guest requests cannot
// populate this table or select a host path. An empty table means offline.
[[maybe_unused]] static bool publish(std::string method,std::string url,Response response){
    std::lock_guard guard(lock);
    if((method!="GET"&&method!="POST")||url.size()>8192||
       response.body.size()>maximum||response.upload.size()>maximum||resources.size()>=256)return false;
    return resources.emplace(std::make_pair(std::move(method),std::move(url)),std::move(response)).second;
}
static U fail(U code,U result=0){ set_last_error(code);return result; }
static bool text(U p,bool wide,std::string &out,U length=invalid){
    const U step=wide?2:1;
    out.clear();
    if(!p)return length==0;
    if(length!=invalid&&length>8192)return false;
    for(U i=0;i<=8192;i++){
        if(i==length)return true;
        if(!gm_valid(p,(i+1)*step))return false;
        U ch=wide?rd16(p+i*2):rd8(p+i);
        if(!ch)return length==invalid;
        if(ch>127)return false;
        out.push_back(char(ch));
    }
    return false;
}
static Handle *find(U id){
    auto it=handles.find(id);
    return it==handles.end()?nullptr:&it->second;
}
static U add(Kind kind,U parent,std::string url={},std::string method={}){
    if(next_id==0x5c000000||handles.size()>=256)return fail(8);
    auto id=next_id++;
    auto &h=handles[id];
    h.kind=kind;h.parent=parent;
    if(parent)h.callback=find(parent)->callback;
    h.url=std::move(url);h.method=std::move(method);
    return id;
}
static void erase(U id){
    for(auto it=handles.upper_bound(id);it!=handles.end();){
        if(it->second.parent!=id){++it;continue;}
        const U child=it->first;
        erase(child);
        it=handles.upper_bound(child);
    }
    handles.erase(id);
}
static U open(X86 *c,bool wide){
    std::string agent;
    if(arg(c,0)&&!text(arg(c,0),wide,agent))return fail(87);
    if(arg(c,1)>1||arg(c,2)||arg(c,3)||arg(c,4)&0x10000000)return fail(50);
    return add(Kind::session,0);
}
static U connect(X86 *c,bool wide){
    auto id=arg(c,0);
    auto h=find(id);
    if(!h||h->kind!=Kind::session)return fail(12018);
    std::string host;
    if(!text(arg(c,1),wide,host)||host.empty()||host.find_first_of("/:@\\")!=std::string::npos)return fail(87);
    const U port=arg(c,2),service=arg(c,5);
    if((service!=1&&service!=3)||arg(c,3)||arg(c,4)||port>65535||arg(c,7))return fail(50);
    if(service==1&&port&&port!=21)return fail(12029);
    if(service==3&&port&&port!=80&&port!=443)host+=":"+std::to_string(port);
    return add(service==1?Kind::ftp:Kind::http,id,host);
}
static U request(X86 *c,bool wide){
    auto id=arg(c,0);
    auto h=find(id);
    if(!h||h->kind!=Kind::http)return fail(12018);
    std::string method="GET",path="/";
    if((arg(c,1)&&!text(arg(c,1),wide,method))||(arg(c,2)&&!text(arg(c,2),wide,path))
        ||path.empty()||path.front()!='/')return fail(87);
    if((method!="GET"&&method!="POST")||arg(c,7))return fail(50);
    return add(Kind::request,id,((arg(c,6)&0x800000)?"https://":"http://")+h->url+path,method);
}
static U receive(Handle &h){
    h.ready=false;h.sending=false;h.position=0;
    auto it=resources.find({h.method,h.url});
    if(it==resources.end()){h.upload.clear();return fail(12029);}
    if(h.upload!=it->second.upload){h.upload.clear();return fail(12019);}
    h.upload.clear();h.bytes=it->second.body;h.ready=true;
    return 1;
}
static U url(X86 *c){
    auto id=arg(c,0);
    auto h=find(id);
    if(!h||h->kind!=Kind::session)return fail(12018);
    std::string name;
    if(!text(arg(c,1),true,name)||(!name.starts_with("http://")&&!name.starts_with("https://")))return fail(12005);
    if(arg(c,2)||arg(c,3)||arg(c,5))return fail(50);
    U child=add(Kind::request,id,name,"GET");
    if(child&&!receive(*find(child))){erase(child);return 0;}
    return child;
}
static U headers(Handle &h,U p,U n,bool wide){
    if(h.sending||h.ready)return fail(12019);
    std::string value;
    if(!text(p,wide,value,n)||h.headers.size()+value.size()>8192)return fail(87);
    h.headers+=value;
    return 1;
}
static U send(X86 *c,bool wide){
    auto h=find(arg(c,0));
    if(!h||h->kind!=Kind::request)return fail(12018);
    if(h->sending)return fail(12019);
    U p=arg(c,3),n=arg(c,4);
    if((n&&(!span(p,n)||n>maximum))||(wide&&arg(c,2)==invalid))return fail(87);
    if(arg(c,1)||arg(c,2)){
        if(!headers(*h,arg(c,1),arg(c,2),wide))return 0;
    }
    if(n)h->upload.assign(reinterpret_cast<char*>(g_mem+p),n);
    return receive(*h);
}
static U begin(X86 *c){
    auto h=find(arg(c,0));
    if(!h||h->kind!=Kind::request)return fail(12018);
    if(h->sending||h->ready)return fail(12019);
    const U b=arg(c,1);
    if(!span(b,40)||rd32(b)!=40||rd32(b+4)||arg(c,2)||arg(c,3)||arg(c,4))return fail(87);
    U p=rd32(b+20),n=rd32(b+24),total=rd32(b+28);
    if(n>total||total>maximum||(n&&!span(p,n)))return fail(87);
    if((rd32(b+8)||rd32(b+12))&&!headers(*h,rd32(b+8),rd32(b+12),true))return 0;
    h->expected=total;h->sending=true;
    if(n)h->upload.assign(reinterpret_cast<char*>(g_mem+p),n);
    return 1;
}
static U transfer(X86 *c,bool write){
    auto h=find(arg(c,0));
    U p=arg(c,1),n=arg(c,2),out=arg(c,3);
    if(!span(out,4))return fail(87);
    wr32(out,0);
    if(!h)return fail(6);
    if(write?!h->sending:!h->ready)return fail(12019);
    if(n&&!span(p,n))return fail(998);
    if(write){
        if(n>h->expected-h->upload.size())return fail(87);
        if(n)h->upload.append(reinterpret_cast<char*>(g_mem+p),n);
    }else{
        n=std::min(n,U(h->bytes.size()-h->position));
        if(n)std::memcpy(g_mem+p,h->bytes.data()+h->position,n);
        h->position+=n;
    }
    wr32(out,n);return 1;
}
static U end(X86 *c){
    auto h=find(arg(c,0));
    if(!h||!h->sending||h->expected!=h->upload.size())return fail(12019);
    if(arg(c,1)||arg(c,2)||arg(c,3))return fail(87);
    return receive(*h);
}
static U query(X86 *c){
    auto h=find(arg(c,0));
    if(!h||h->kind!=Kind::request||!h->ready)return fail(12019);
    const U flags=arg(c,1),item=flags&~0x20000000u,p=arg(c,2),size=arg(c,3),idx=arg(c,4);
    if(!span(size,4)||(idx&&!span(idx,4)))return fail(87);
    if((idx&&rd32(idx))||(item!=19&&item!=5))return fail(12150);
    const U number=item==19?200:U(h->bytes.size());
    const auto digits=std::to_string(number);
    const bool numeric=flags&0x20000000;
    const U need=numeric?4:U(2*digits.size()+2);
    if(rd32(size)<need||!p){wr32(size,need);return fail(122);}
    if(!span(p,need))return fail(998);
    if(numeric)wr32(p,number);
    else for(U i=0;i<=digits.size();i++)wr16(p+2*i,digits[i]);
    wr32(size,numeric?4:need-2);
    if(idx)wr32(idx,1);
    return 1;
}
static U ftp(X86 *c,bool download){
    auto id=arg(c,0);
    auto h=find(id);
    if(!h||h->kind!=Kind::ftp)return fail(12018);
    std::string path;
    if(!text(arg(c,1),false,path)||path.empty())return fail(87);
    if(download){
        std::string local;
        if(!text(arg(c,2),false,local)||local.empty())return fail(87);
        return fail(5); // Read-only guest volume.
    }
    if(arg(c,2)!=0x80000000||arg(c,4))return fail(50);
    const auto name="ftp://"+h->url+(path[0]=='/'?"":"/")+path;
    auto it=resources.find({"GET",name});
    if(it==resources.end())return fail(12029);
    auto child=add(Kind::file,id,name);
    if(child){auto f=find(child);f->ready=true;f->bytes=it->second.body;}
    return child;
}
static U seek(X86 *c){
    auto h=find(arg(c,0));
    if(!h||!h->ready)return fail(12019,invalid);
    const U high=arg(c,2),origin=arg(c,3);
    if(origin>2||arg(c,4)||(high&&(!span(high,4)||rd32(high))))return fail(87,invalid);
    int64_t pos=origin==2?h->bytes.size():origin==1?h->position:0;
    pos+=int32_t(arg(c,1));
    if(pos<0||pos>int64_t(h->bytes.size()))return fail(131,invalid);
    return h->position=U(pos);
}
static U size(X86 *c){
    auto h=find(arg(c,0));
    if(!h||h->kind!=Kind::file)return fail(12018,invalid);
    if(U high=arg(c,1)){
        if(!span(high,4))return fail(87,invalid);
        wr32(high,0);
    }
    return U(h->bytes.size());
}
static U available(X86 *c){
    auto h=find(arg(c,0));
    if(!h||!h->ready)return fail(12019);
    if(!span(arg(c,1),4)||arg(c,2)||arg(c,3))return fail(87);
    wr32(arg(c,1),U(h->bytes.size()-h->position));return 1;
}
static U status(X86 *c){
    auto h=find(arg(c,0));
    if(!h)return fail(6,invalid);
    // All supported operations use zero context, with no status notifications.
    return std::exchange(h->callback,arg(c,1));
}
static U close(X86 *c){
    U id=arg(c,0);
    if(!find(id))return fail(6);
    erase(id);return 1;
}
static U add_headers(X86 *c){
    auto h=find(arg(c,0));
    if(!h||h->kind!=Kind::request)return fail(12018);
    if(arg(c,3)&~0x20000000u)return fail(50);
    return headers(*h,arg(c,1),arg(c,2),false);
}
static U response(X86 *c){
    U error=arg(c,0),out=arg(c,1),n=arg(c,2);
    if(!span(error,4)||!span(n,4))return fail(87);
    if(!rd32(n)||!out){wr32(n,1);return fail(122);}
    if(!span(out,2))return fail(998);
    wr32(error,0);wr16(out,0);wr32(n,0);return 1;
}
static U cookie(X86 *c){
    std::string url;
    if(!text(arg(c,0),true,url)||(!url.starts_with("http://")&&!url.starts_with("https://")))return fail(12005);
    return fail(12162); // ERROR_HTTP_COOKIE_DECLINED. No cookie store.
}
#define OFFLINE_ENTRY(name,expr) static void name(X86 *c){std::lock_guard guard(lock);set_eax(c,expr);}
OFFLINE_ENTRY(InternetOpenA,open(c,false))
OFFLINE_ENTRY(InternetOpenW,open(c,true))
OFFLINE_ENTRY(InternetConnectA,connect(c,false))
OFFLINE_ENTRY(InternetConnectW,connect(c,true))
OFFLINE_ENTRY(InternetOpenUrlW,url(c))
OFFLINE_ENTRY(InternetCloseHandle,close(c))
OFFLINE_ENTRY(InternetSetStatusCallbackA,status(c))
OFFLINE_ENTRY(InternetReadFile,transfer(c,false))
OFFLINE_ENTRY(InternetWriteFile,transfer(c,true))
OFFLINE_ENTRY(InternetQueryDataAvailable,available(c))
OFFLINE_ENTRY(InternetGetLastResponseInfoW,response(c))
OFFLINE_ENTRY(InternetSetCookieW,cookie(c))
OFFLINE_ENTRY(InternetSetFilePointer,seek(c))
OFFLINE_ENTRY(HttpOpenRequestA,request(c,false))
OFFLINE_ENTRY(HttpOpenRequestW,request(c,true))
OFFLINE_ENTRY(HttpAddRequestHeadersA,add_headers(c))
OFFLINE_ENTRY(HttpSendRequestA,send(c,false))
OFFLINE_ENTRY(HttpSendRequestW,send(c,true))
OFFLINE_ENTRY(HttpSendRequestExW,begin(c))
OFFLINE_ENTRY(HttpEndRequestW,end(c))
OFFLINE_ENTRY(HttpQueryInfoW,query(c))
OFFLINE_ENTRY(FtpOpenFileA,ftp(c,false))
OFFLINE_ENTRY(FtpGetFileSize,size(c))
OFFLINE_ENTRY(FtpGetFileA,ftp(c,true))
#undef OFFLINE_ENTRY
}
