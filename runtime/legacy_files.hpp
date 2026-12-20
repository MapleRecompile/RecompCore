#pragma once
// Guest-only file policy. Never pass a guest path straight to host I/O.
namespace legacy_files {
static bool valid(uint32_t p,uint32_t n) { return p && gm_valid(p,n); }
static void fail(X86 *c,uint32_t code,uint32_t value=0) {
    set_last_error(code);
    set_eax(c,value);
}
static bool disk(uint32_t h) {
    std::string path;
    int64_t offset;
    return win32_file_handle_position(h,&path,&offset);
}
static void deny_write(X86 *c) {
    fail(c,disk(arg(c,0))?5:6);
}
static void flush(X86 *c) { deny_write(c); }
static void truncate_file(X86 *c) { deny_write(c); }

// Legacy HFILE reads share the same handle and cursor as ReadFile/CloseHandle.
static void open(X86 *c,bool extended) {
    auto path=arg(c,0), info=extended?arg(c,1):0, mode=arg(c,extended?2:1);
    if (extended && !valid(info,136)) return fail(c,998,UINT32_MAX);
    auto reject=[&](unsigned error) {
        if (info) wr16(info+2,error);
        fail(c,error,UINT32_MAX);
    };
    if (info && (mode&0x8000)) {
        path=info+8;
        mode&=~0x8000u;
        if (!std::memchr(g_mem+path,0,128)) return reject(206);
    }
    std::string name;
    auto error=readonly_name(path,name,false);
    if (info) {
        std::memset(g_mem+info,0,136);
        wr8(info,136);wr8(info+1,1);
        if (name.size()>=128) return reject(206);
        gm_put_str(info+8,name.c_str(),128);
        path=info+8;
    }
    if (error) return reject(error);
    if (mode&0x1203) return reject(5); // write, create or delete
    if (mode&~(extended?0x40f0u:0x70u)) return reject(87);
    if (mode&0x80) return set_eax(c,0); // OF_PARSE
    OsStat st{};
    auto host=win32_host_path(name);
    if (host.empty() || os_stat(host.c_str(),&st)) return reject(2);
    if (st.is_dir) return reject(5);
    if (mode&0x4000) return set_eax(c,1); // OF_EXIST, no live descriptor
    uint32_t args[]={path,0x80000000,1,0,3,0,0};
    auto h=crt::win32_call(c,"CreateFileA",args,7);
    if (h==UINT32_MAX) return reject(get_last_error());
    set_eax(c,h);
}
static void open_file(X86 *c) { open(c,true); }
static void lopen(X86 *c) { open(c,false); }

static int standard(X86 *c,uint32_t h) {
    if (!h || h==UINT32_MAX || disk(h)) return -1;
    for (int fd=0;fd<3;fd++) {
        uint32_t id=uint32_t(-10-fd);
        if (crt::win32_call(c,"GetStdHandle",&id,1)==h) return fd;
    }
    return -1;
}
static void console_mode(X86 *c) {
    auto out=arg(c,1);
    if (!valid(out,4)) return fail(c,998);
    auto fd=standard(c,arg(c,0));
    if (fd<0) return fail(c,6);
    wr32(out,fd?3:7);
    set_eax(c,1);
}
static void output(X86 *c,bool file,bool wide) {
    auto h=arg(c,0), p=arg(c,1), n=arg(c,2), out=arg(c,3);
    if (out && !valid(out,4)) return fail(c,998);
    if (out) wr32(out,0);
    if (arg(c,4)) return fail(c,87);
    if (file && disk(h)) return fail(c,5);
    int fd=standard(c,h);
    if (fd<=0) return fail(c,6);
    unsigned width=wide?2:1;
    if (n && (n>UINT32_MAX/width || !valid(p,n*width))) return fail(c,998);
    auto stream=fd==2?stderr:stdout;
    uint32_t done=0;
    if (wide) {
        // Keep embedded NULs and count UTF-16 units, not UTF-8 bytes.
        while (done<n) {
            uint32_t end=done;
            while (end<n && rd16(p+2*end)) ++end;
            auto text=gm_wstr(p+2*done,end-done);
            if (std::fwrite(text.data(),1,text.size(),stream)!=text.size()) break;
            done=end;
            if (done<n) {
                if (std::fputc(0,stream)==EOF) break;
                ++done;
            }
        }
    } else if (n) done=uint32_t(std::fwrite(g_mem+p,1,n,stream));
    if (out) wr32(out,done);
    if (done!=n || std::fflush(stream)) return fail(c,29);
    set_eax(c,1);
}
static void write_file(X86 *c) { output(c,true,false); }
static void console_a(X86 *c) { output(c,false,false); }
static void console_w(X86 *c) { output(c,false,true); }

static uint32_t directory(uint32_t p) {
    if (!p) return 0;
    std::string name;
    if (auto err=readonly_name(p,name)) return err;
    if (name=="C:\\" || name=="c:\\" || name=="\\" || name==".") return 0;
    OsStat st{};
    auto host=win32_host_path(name);
    return host.empty() || os_stat(host.c_str(),&st) || !st.is_dir?3:0;
}
static void volume(X86 *c) {
    if (auto err=directory(arg(c,0))) return fail(c,err);
    for (unsigned i:{3,4,5}) if (arg(c,i) && !valid(arg(c,i),4)) return fail(c,998);
    for (unsigned i:{1,6}) if (arg(c,i)) {
        auto cap=arg(c,i+1);
        if (cap<(i==1?1u:6u)) return fail(c,234);
        if (cap>UINT32_MAX/2 || !valid(arg(c,i),cap*2)) return fail(c,998);
    }
    volume_information_named(c,"",true);
}
static void space(X86 *c) {
    if (auto err=directory(arg(c,0))) return fail(c,err);
    for (unsigned i=1;i<=3;i++) if (arg(c,i) && !valid(arg(c,i),8)) return fail(c,998);
    // Match the kit's disk_free_space geometry (4096-byte clusters).
    for (unsigned i=1;i<=3;i++) if (auto p=arg(c,i)) {
        wr32(p,0);wr32(p+4,i==2?2:1);
    }
    set_eax(c,1);
}
static void temp_name(X86 *c) {
    std::string dir;
    if (auto err=readonly_name(arg(c,0),dir,false)) return fail(c,err);
    auto prefix=arg(c,1), unique=arg(c,2), out=arg(c,3);
    if (!unique) return fail(c,5); // Allocating a unique name requires creation.
    if (dir.back()!='\\' && dir.back()!='/') dir+='\\';
    for (unsigned i=0;i<3;i++) {
        if (!valid(prefix,i+1)) return fail(c,998);
        char ch=char(rd8(prefix+i));
        if (!ch) break;
        if (std::string_view("<>:\"/\\|?*").find(ch)!=std::string_view::npos) return fail(c,123);
        dir+=ch;
    }
    char tail[10];
    std::snprintf(tail,sizeof tail,"%X.tmp",unique&65535u);
    dir+=tail;
    if (dir.size()>=260) return fail(c,206);
    if (!valid(out,uint32_t(dir.size()+1))) return fail(c,998);
    gm_put_str(out,dir.c_str(),260);
    set_eax(c,unique);
}
static void exists(X86 *c) {
    OsStat st{};
    if (auto err=readonly_lookup(arg(c,0),true,ReadonlyOp::Query,st)) return fail(c,err);
    set_eax(c,1);
}
static void folder(X86 *c,bool special) {
    auto id=arg(c,special?2:1), out=arg(c,special?1:4);
    auto reject=[&](unsigned err) { fail(c,err,special?0:0x80070000u|err); };
    if (!valid(out,520) || (!special && (arg(c,2) || arg(c,3)>1))) return reject(87);
    const auto key=id&255;
    if (key!=5 && key!=26 && key!=28 && key!=35) return reject(87);
    auto name=shell_folder_guest_path(key,false);
    if (name.empty()) return reject(3);
    if ((special && arg(c,3)) || (id&0x8000)) {
        auto host=win32_host_path(name);
        OsStat st{};
        if (host.empty() || os_stat(host.c_str(),&st) || !st.is_dir) return reject(5);
    }
    gm_put_wstr(out,name,260);
    set_eax(c,special?1:0);
}
static void special_folder(X86 *c) { folder(c,true); }
static void folder_path(X86 *c) { folder(c,false); }
} // namespace legacy_files

namespace legacy_files {
static void profile_int(X86 *c) {
    const auto section=arg(c,0), key=arg(c,1), fallback=arg(c,2), path=arg(c,3);
    if (!section || !key || !path) return set_eax(c,fallback);
    auto buf=heap_alloc(128,true);
    if (!buf) return fail(c,8,fallback);
    uint32_t args[]={section,key,0,buf,64,path};
    auto n=crt::win32_call(c,"GetPrivateProfileStringW",args,6);
    auto text=gm_wstr(buf,n);
    heap_free(buf);
    if (text.empty()) return set_eax(c,fallback);
    size_t i=text[0]=='-' || text[0]=='+'?1:0;
    unsigned base=10;
    if (i+1<text.size() && text[i]=='0' && (text[i+1]=='x' || text[i+1]=='X')) {
        base=16; i+=2;
    }
    uint32_t value=0;
    for (;i<text.size();++i) {
        auto ch=text[i];
        unsigned digit=ch>='0' && ch<='9'?ch-'0':
                       (ch|32)>='a' && (ch|32)<='f'?(ch|32)-'a'+10:16;
        if (digit>=base) break;
        value=value*base+digit;
    }
    set_eax(c,text[0]=='-'?0-value:value);
}
}

namespace legacy_files {
static void url_escape(X86 *c) {
    constexpr uint32_t spaces=0x04000000, keep_query=0x02000000, percent=0x1000,
                       segment=0x2000, utf8=0x40000, invalid=0x80070057;
    auto src=arg(c,0), dst=arg(c,1), len=arg(c,2), flags=arg(c,3);
    if (!valid(src,2) || !valid(len,4) || !dst ||
        (flags&~(spaces|keep_query|percent|segment|utf8)) ||
        ((flags&spaces) && (flags&(percent|segment))) ||
        ((flags&keep_query) && !(flags&spaces))) return set_eax(c,invalid);
    std::u16string out;
    auto encode=[&](unsigned byte) {
        constexpr char hex[]="0123456789ABCDEF";
        out+=u'%';out+=hex[byte>>4];out+=hex[byte&15];
    };
    bool query=false;
    for (unsigned i=0;;++i) {
        if (i>=32768 || !valid(src,2*i+2)) return set_eax(c,invalid);
        unsigned ch=rd16(src+2*i);
        if (!ch) break;
        if (!(flags&segment) && (ch=='?' || ch=='#')) query=true;
        if (query && (!(flags&spaces) || (flags&keep_query))) out+=char16_t(ch);
        else if (ch==' ') encode(ch);
        else if (flags&spaces) out+=char16_t(ch);
        else if (ch>=128 && (flags&utf8)) {
            unsigned units=1;
            if (ch>=0xd800 && ch<=0xdbff && valid(src,2*i+4)) {
                auto low=rd16(src+2*i+2);
                if (low>=0xdc00 && low<=0xdfff) units=2;
            }
            for (unsigned char byte:gm_wstr(src+2*i,units)) encode(byte);
            i+=units-1;
        } else if (ch<32 || (ch>=127 && ch<=255) ||
                   (ch<128 && std::string_view("^&`{}|][\"<>\\").find(char(ch))!=std::string_view::npos) ||
                   ((flags&segment) && (ch=='#'||ch=='?'||ch=='/')) ||
                   ((flags&percent) && ch=='%')) encode(ch);
        else out+=char16_t(ch);
    }
    auto size=uint32_t(out.size());
    if (rd32(len)<=size) {wr32(len,size+1);return set_eax(c,0x80004003);}
    if (!valid(dst,2*(size+1))) return set_eax(c,invalid);
    for (uint32_t i=0;i<size;i++) wr16(dst+2*i,out[i]);
    wr16(dst+2*size,0);wr32(len,size);set_eax(c,0);
}
}
