#pragma once
#include <cstdint>
#include <string>
#include <string_view>

// English XP profiles, Gregorian calendar, single-byte ANSI literals.
// The guest adapter owns pointer validation, local time and LastError.
namespace recompcore::nls {
struct Fields {
    unsigned year, month, day, hour, minute, second, millis;
};

inline bool valid_date(const Fields &v) {
    constexpr unsigned days[]{0,31,28,31,30,31,30,31,31,30,31,30,31};
    const auto y=v.year;
    const bool leap=y%4==0 && (y%100!=0 || y%400==0);
    return y>=1601 && y<=9999 && v.month>=1 && v.month<=12 &&
           v.day>=1 && v.day<=days[v.month]+(v.month==2 && leap);
}

inline unsigned weekday(const Fields &v) {
    // March-based year keeps the leap day at the end.
    constexpr unsigned offsets[]{0,3,2,5,0,3,5,1,4,6,2,4};
    const unsigned y=v.year-(v.month<3);
    return (y+y/4-y/100+y/400+offsets[v.month-1]+v.day)%7;
}

inline unsigned format(bool date, unsigned locale, unsigned flags, const Fields &v,
                       const char *custom, std::string &out) {
    constexpr unsigned bad_argument=87, bad_flags=1004;
    constexpr std::string_view months[]{"January","February","March","April","May","June",
                                        "July","August","September","October","November","December"};
    constexpr std::string_view days[]{"Sunday","Monday","Tuesday","Wednesday","Thursday","Friday","Saturday"};
    const bool us=locale==0x409;
    if(!us && locale!=0x809) return bad_argument;
    if(date ? !valid_date(v) : (v.hour>23 || v.minute>59 || v.second>59 || v.millis>999))
        return bad_argument;
    if(custom && (date ? flags!=0 : (flags&0x80000000u)!=0)) return bad_flags;
    flags&=~0x80000000u; // LOCALE_NOUSEROVERRIDE, fixed profiles have no user overrides
    std::string_view picture;
    if(date){
        switch(flags){
        case 0: case 1: picture=us?"M/d/yyyy":"dd/MM/yyyy";break;
        case 2: picture=us?"dddd, MMMM d, yyyy":"dd MMMM yyyy";break;
        case 8: picture="MMMM yyyy";break;
        default:return bad_flags;
        }
    } else {
        if(flags&~15u) return bad_flags;
        picture=us?"h:mm:ss tt":"HH:mm:ss";
    }
    if(custom) picture=custom;
    out.clear();
    auto number=[&](unsigned value,size_t width){
        auto digits=std::to_string(value);
        if(width>digits.size()) out.append(width-digits.size(),'0');
        out+=digits;
    };
    bool quoted=false;
    size_t end=0;
    for(size_t i=0;i<picture.size();){
        char c=picture[i++];
        if(c=='\''){
            if(i<picture.size() && picture[i]==c){out+=c;++i;}
            else quoted=!quoted;
            continue;
        }
        if(quoted || (date?std::string_view("dMyg"):std::string_view("hHmst")).find(c)==std::string_view::npos){
            out+=c;
            continue;
        }
        size_t n=1;
        while(i<picture.size() && picture[i]==c){++i;++n;}
        if(!date && ((c=='m' && (flags&1)) || (c=='s' && (flags&3)) || (c=='t' && (flags&4)))){
            out.resize(end);
            continue;
        }
        switch(c){
        case 'd':
            if(n<3) number(v.day,n);
            else out+=days[weekday(v)].substr(0,n==3?3:std::string_view::npos);
            break;
        case 'M':
            if(n<3) number(v.month,n);
            else out+=months[v.month-1].substr(0,n==3?3:std::string_view::npos);
            break;
        case 'y':number(n<3?v.year%100:v.year,n<3?n:4);break;
        case 'g':out+="A.D.";break;
        case 'h':case 'H':
            number(c=='H' || (flags&8)?v.hour:(v.hour+11)%12+1,n==1?1:2);break;
        case 'm':number(v.minute,n==1?1:2);break;
        case 's':number(v.second,n==1?1:2);break;
        case 't':out+=v.hour<12?'A':'P';if(n>1) out+='M';break;
        }
        end=out.size();
    }
    return 0;
}
} // namespace recompcore::nls
