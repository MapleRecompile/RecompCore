// Exercise the kit's integer template with a bounded, synthetic guest frame.
#include <initializer_list>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstring>
constexpr unsigned EINVAL_=22, ERANGE_=34, source_addr=64;
struct X86 { unsigned args[3], error=123; uint64_t value=0; };
static const char* input;
static const char16_t* wide;
static unsigned stop;
static unsigned arg(X86* c,unsigned i){return c->args[i];}
static void set_errno(X86* c,unsigned n){c->error=n;}
static void set_eax(X86* c,unsigned n){c->value=n;}
static void set_eax64(X86* c,uint64_t n){c->value=n;}
static void range(unsigned p,unsigned bytes){assert(p==8 && bytes==4);}
static void wr32(unsigned p,unsigned n){range(p,4);stop=n;}
static unsigned string_length(unsigned p,unsigned unit){
    assert(p==source_addr && (unit==1 || unit==2));
    if(unit==2){
        unsigned n=0;
        while(wide[n])++n;
        return n;
    }
    return std::strlen(input);
}
template<unsigned U> unsigned get(unsigned p,unsigned i){
    assert(i<string_length(p,U));
    return U==2 ? unsigned(wide[i]) : uint8_t(input[i]);
}
#include "integer.inc"

int main(){
    struct Case {const char *token; const char16_t *units; unsigned base;};
    const Case cases[]={
#include "cases.inc"
    };
    for(auto item:cases){
        input=item.token;
        wide=item.units;
        for(auto parse:{&integer<1,32,true>, &integer<1,32,false>,
                        &integer<1,64,true>, &integer<1,64,false>,
                        &integer<1,32,true,true>, &integer<1,64,true,true>,
                        &integer<2,64,true,true>}){
            if(item.base!=10 && (parse==&integer<1,64,true,true> || parse==&integer<2,64,true,true>))continue;
            X86 c{{source_addr,8,item.base}};
            stop=0;
            parse(&c);
            std::printf("%llu %u %u\n",(unsigned long long)c.value,stop,c.error);
        }
    }
}
