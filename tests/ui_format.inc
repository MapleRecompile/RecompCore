// Pin the XP adapter's literal fallback. Unknown specifiers must not consume
// the next numeric argument. A trailing percent terminates the format.
{
    const unsigned result=buf+128;
    wr32(buf+64,27);
    gm_put_str(buf,"%Q:%u%",32);
    memset(arena+result,0xcc,16);
    assert(invoke("wvsprintfA",{result,buf,buf+64})==5);
    assert(gm_str(result)=="%Q:27" && rd8(result+6)==0xcc);
    gm_put_str(buf,"",32);
    assert(!invoke("wvsprintfA",{result,buf,buf+64}) && !rd8(result));
    gm_put_str(buf,"%u",32);
    assert(invoke("wvsprintfA",{0,buf,buf+64})==2);
}
