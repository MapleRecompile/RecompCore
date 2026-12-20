#pragma once
#include <cstdint>

// XP English guest profiles. Text is single-byte CP1252, including the pound sign.
// A zero radix denotes a text-only field. ILANGUAGE is hexadecimal.
namespace recompcore::nls {
struct LocaleField {
    unsigned id, radix;
    const char *us, *gb;
};
inline constexpr LocaleField locale_fields[]{
    {0x0001,16,"0409","0809"},
    {0x0002,0,"English (United States)","English (United Kingdom)"},
    {0x0003,0,"ENU","ENG"},
    {0x0005,10,"1","44"},
    {0x0006,0,"United States","United Kingdom"},
    {0x0007,0,"USA","GBR"},
    {0x000b,10,"437","850"},
    {0x000c,0,",",","},
    {0x000d,10,"1","0"},
    {0x000e,0,".","."},
    {0x000f,0,",",","},
    {0x0010,0,"3;0","3;0"},
    {0x0011,10,"2","2"},
    {0x0012,10,"1","1"},
    {0x0013,0,"0123456789","0123456789"},
    {0x0014,0,"$","\xa3"},
    {0x0015,0,"USD","GBP"},
    {0x0016,0,".","."},
    {0x0017,0,",",","},
    {0x0018,0,"3;0","3;0"},
    {0x0019,10,"2","2"},
    {0x001b,10,"0","0"},
    {0x001d,0,"/","/"},
    {0x001e,0,":",":"},
    {0x001f,0,"M/d/yyyy","dd/MM/yyyy"},
    {0x0020,0,"dddd, MMMM d, yyyy","dd MMMM yyyy"},
    {0x0021,10,"0","1"},
    {0x0023,10,"0","1"},
    {0x0025,10,"0","1"},
    {0x0028,0,"AM","AM"},
    {0x0029,0,"PM","PM"},
    {0x0050,0,"",""},
    {0x0051,0,"-","-"},
    {0x0059,0,"en","en"},
    {0x005a,0,"US","GB"},
    {0x1001,0,"English","English"},
    {0x1002,0,"United States","United Kingdom"},
    {0x1003,0,"h:mm:ss tt","HH:mm:ss"},
    {0x1004,10,"1252","1252"},
    {0x100c,10,"6","0"},
    {0x1010,10,"1","1"},
};
inline unsigned english_locale(unsigned id,unsigned fallback){
    if(!id||id==0x400||id==0x800)return fallback;
    return id==0x409||id==0x809?id:0;
}

// Use case only as a secondary weight. Explicit lengths can extend past NUL.
// Other scripts keep their UTF-16 units, without full linguistic collation.
template<class Read,class Fold>
unsigned compare(unsigned a,unsigned na,unsigned b,unsigned nb,bool ignore,Read read,Fold fold){
    unsigned i=0,j=0,secondary=2;
    for(;;){
        unsigned x=0,y=0;
        while(i<na&&!x)x=read(a,i++);
        while(j<nb&&!y)y=read(b,j++);
        if(!x||!y)return x?3:y?1:secondary;
        const auto u=fold(x),v=fold(y);
        if(u!=v)return u<v?1:3;
        if(!ignore&&x!=y&&secondary==2)secondary=x==u?1:y==v?3:x<y?1:3;
    }
}
}
