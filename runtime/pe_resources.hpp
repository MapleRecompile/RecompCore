#pragma once
#include <algorithm>
#include <cstdint>
#include <string>
#include "nls-tables.hpp"

// PE32 image-backed resources. Offsets are relative to the resource root
// except for payload RVAs, which are relative to the module base.
namespace recompcore::pe {
struct Key {
    unsigned id=0;
    bool named=false;
    std::u16string text;
    bool operator==(const Key &other)const{
        return named==other.named&&(named?text==other.text:id==other.id);
    }
    void append(unsigned ch){text+=char16_t(ch>='A'&&ch<='Z'?ch+32:ch);}
    bool read(unsigned p,bool wide){
        if(p<=65535){id=p;return true;}
        named=true;
        const unsigned unit=wide?2:1;
        for(unsigned i=0;i<=65535&&gm_valid(p,unit);i++,p+=unit){
            const unsigned ch=wide?rd16(p):cp1252_unicode[rd8(p)];
            if(ch){append(ch);continue;}
            if(text.size()>1&&text.front()=='#'&&std::all_of(text.begin()+1,text.end(),
                [](char16_t c){return c>='0'&&c<='9';})){
                named=false;
                for(size_t j=1;j<text.size();j++){
                    id=id*10+unsigned(text[j]-'0');
                    if(id>65535)return false;
                }
            }
            return true;
        }
        return false;
    }
};

enum class Action {find,load,lock,size};
struct Lookup {
    Action action;
    unsigned handle,language;
    Key type,name;
    unsigned base=0,size=0,root=0,bytes=0,budget=0;
    unsigned entry=0,data=0,length=0,rank=4,missing=1812;
    Lookup(Action op,unsigned h,unsigned lang):action(op),handle(h),language(lang){}
    bool module(unsigned h){
        const auto image=loader_image_base();
        const bool lock=action==Action::lock;
        if((!lock&&(!h||h==image))||(lock&&h>=image&&h-image<loader_image_size())){
            base=image;size=loader_image_size();
        }else{
            const auto *m=loader_module_containing(h);
            if(!m||(!lock&&h!=m->base)||(!m->attached&&!m->attaching))return false;
            base=m->base;size=m->size;
        }
        return base&&gm_valid(base,size);
    }
    bool directory(){
        if(size<64||rd16(base)!=0x5a4d)return false;
        const auto nt=rd32(base+60);
        if(nt>size-24||rd32(base+nt)!=0x4550)return false;
        const unsigned opt=nt+24,n=rd16(base+nt+20);
        if(n<120||n>size-opt||rd16(base+opt)!=0x10b||rd32(base+opt+92)<3)return false;
        const auto rva=rd32(base+opt+112);
        bytes=rd32(base+opt+116);
        if(!rva||rva>size||bytes<16||bytes>size-rva)return false;
        root=base+rva;budget=bytes;
        return true;
    }
    bool walk(unsigned off,unsigned level,bool match){
        if(off>bytes-16)return false;
        const unsigned count=rd16(root+off+12)+rd16(root+off+14);
        if(count>(bytes-off-16)/8||budget<count+1)return false;
        budget-=count+1;
        for(unsigned i=0;i<count;i++){
            const auto p=root+off+16+i*8,raw=rd32(p),value=rd32(p+4),target=value&0x7fffffffu;
            Key key;
            if(raw>>31){
                const auto start=raw&0x7fffffffu;
                if(level==2||start>bytes-2)return false;
                const unsigned n=rd16(root+start);
                if(n>(bytes-start-2)/2||n>budget)return false;
                budget-=n;
                key.named=true;
                for(unsigned j=0;j<n;j++)key.append(rd16(root+start+2+j*2));
            }else{
                if(raw>65535)return false;
                key.id=raw;
            }
            if(level<2){
                const bool selected=match&&key==(level?name:type);
                if(selected)missing=std::max(missing,1814u+level);
                if(!(value>>31)||!walk(target,level+1,selected))return false;
                continue;
            }
            if(value>>31||target>bytes-16)return false;
            const auto leaf=root+target,rva=rd32(leaf),n=rd32(leaf+4);
            if(!rva||rva>size||n>size-rva)return false;
            if(action==Action::find){
                if(!match||(language&&language!=key.id))continue;
                const unsigned priority=language==key.id?0:key.id==0x809?1:2;
                if(priority>=rank)continue;
                rank=priority;
            }else if(handle!=(action==Action::lock?base+rva:leaf))continue;
            entry=leaf;data=base+rva;length=n;
        }
        return true;
    }
};

static void dispatch(X86 *c,Action action,bool wide=false,bool extended=false){
    const auto fail=[c](unsigned code){set_last_error(code);set_eax(c,0);};
    const auto h=arg(c,0);
    Lookup query(action,action==Action::lock?h:arg(c,1),extended?arg(c,3)&65535:0);
    if(!query.module(h))return fail(action==Action::lock?1812:126);
    if(action==Action::find){
        if(!query.name.read(arg(c,extended?2:1),wide)||!query.type.read(arg(c,extended?1:2),wide))
            return fail(87);
        query.missing=1813;
    }
    if(!query.directory()||!query.walk(0,0,action==Action::find))return fail(1812);
    if(!query.entry)return fail(query.missing);
    set_eax(c,action==Action::find?query.entry:action==Action::size?query.length:query.data);
}
}

static void guest_find_resource_a(X86 *c){recompcore::pe::dispatch(c,recompcore::pe::Action::find);}
static void guest_find_resource_w(X86 *c){recompcore::pe::dispatch(c,recompcore::pe::Action::find,true);}
static void guest_find_resource_ex_w(X86 *c){recompcore::pe::dispatch(c,recompcore::pe::Action::find,true,true);}
static void guest_load_resource(X86 *c){recompcore::pe::dispatch(c,recompcore::pe::Action::load);}
static void guest_lock_resource(X86 *c){recompcore::pe::dispatch(c,recompcore::pe::Action::lock);}
static void guest_sizeof_resource(X86 *c){recompcore::pe::dispatch(c,recompcore::pe::Action::size);}
