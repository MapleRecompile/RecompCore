#pragma once
#include <cstdint>
#include <string>
#include <string_view>
#include <vector>

// Lexical XP paths only. Never resolve a guest path against host storage.
namespace recompcore::xp {
using View=std::u16string_view;
inline int drive(View s){
    if(s.size()<2||s[1]!=u':')return -1;
    unsigned c=s[0]|32u;
    return c>='a'&&c<='z'?int(c-'a'):-1;
}
inline bool root(View s){
    if(s==u"\\"||(drive(s)>=0&&s.substr(2)==u"\\"))return true;
    if(!s.starts_with(u"\\\\"))return false;
    auto share=s.find(u'\\',2);
    return share==View::npos||s.find(u'\\',share+1)==View::npos;
}
inline std::u16string canonical(View path){
    std::u16string prefix;
    unsigned floor=0;
    if(path.starts_with(u"\\\\")){
        prefix=u"\\\\";
        path.remove_prefix(2);
        floor=2; // server and share
    }else{
        if(drive(path)>=0){
            prefix=path.substr(0,2);
            path.remove_prefix(2);
        }
        if(path.starts_with(u'\\')){
            prefix+=u'\\';
            path.remove_prefix(1);
        }
    }
    std::vector<View> components;
    while(!path.empty()){
        auto end=path.find(u'\\');
        auto part=path.substr(0,end);
        if(part==u".."){
            if(components.size()>floor)components.pop_back();
        }else if(!part.empty()&&part!=u".")components.push_back(part);
        if(end==View::npos)break;
        path.remove_prefix(end+1);
        if(path.empty()&&!components.empty())components.push_back({});
    }
    bool first=true;
    for(auto part:components){
        if(!first)prefix+=u'\\';
        prefix+=part;
        first=false;
    }
    if(prefix.empty()||(prefix.size()==2&&drive(prefix)>=0))prefix+=u'\\';
    return prefix;
}

inline bool integer(View s,unsigned flags,uint32_t &value){
    if(flags>1)return false;
    while(!s.empty()&&(s[0]==32||(s[0]>=9&&s[0]<=13)))s.remove_prefix(1);
    bool negative=s.starts_with(u'-');
    if(negative||s.starts_with(u'+'))s.remove_prefix(1);
    unsigned base=10;
    if(flags&&(s.starts_with(u"0x")||s.starts_with(u"0X"))){
        base=16;
        negative=false;
        s.remove_prefix(2);
    }
    uint32_t result=0;
    bool any=false;
    for(unsigned c:s){
        unsigned lower=c|32;
        unsigned d=c>='0'&&c<='9'?c-'0':lower>='a'&&lower<='f'?lower-'a'+10:16;
        if(d>=base)break;
        any=true;
        result=result*base+d;
    }
    if(any)value=negative?0u-result:result;
    return any;
}
}
