#pragma once
static std::map<std::string,ImportShim> table;
static std::set<std::string> seen;
static bool continue_startup;
#include "guest-policy.inc"
void imports_register(const ImportShim *rows,size_t count){
    for(size_t i=0;i<count;i++){
        auto e=rows[i];
        assert(allowed(std::string(e.dll)+"!"+e.name));
        assert(e.fn&&table.emplace(e.name,e).second);
    }
}
static void install(bool continue_startup){
#include "guest-table.inc"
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
