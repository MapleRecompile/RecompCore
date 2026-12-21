// Inside S11Frame::check, after the normal return and ABI checks. Keep guest
// strings and buffers inside the worker. Only compare checksums offline.
const auto &api = tramps()[idx].name;
auto a = [&](unsigned i) { return rd32(sp+4+4*i); };
const uint32_t result = c->r[R_EAX];
uint64_t bytes = 0, hash = 14695981039346656037ULL;
auto mix = [&](uint32_t p, uint64_t n) {
    if (!p || !n) return;
    if (n > UINT32_MAX || !gm_valid(p, uint32_t(n))) std::abort();
    bytes += n;
    for (uint64_t i=0; i<n; ++i) hash = (hash ^ g_mem[p+i])*1099511628211ULL;
};
if (api=="RegCreateKeyExA") {
    mix(a(7),4);
    mix(a(8),4);
} else if (api=="RegQueryValueExA") {
    mix(a(3),4);
    mix(a(5),4);
    if (!result && a(5)) mix(a(4),rd32(a(5)));
} else if (api=="RegSetValueExA") {
    mix(a(4),a(5));
} else if (api=="GetSystemTimeAsFileTime" || api=="QueryPerformanceCounter" ||
           api=="QueryPerformanceFrequency") {
    mix(a(0),8);
} else if (api=="GetLocalTime") {
    mix(a(0),16);
} else if (api=="SystemTimeToFileTime") {
    mix(a(1),8);
} else if (api=="memcpy" || api=="memset" || api=="memmove") {
    mix(a(0),a(2));
} else if (api=="MultiByteToWideChar" || api=="WideCharToMultiByte") {
    if (a(5) && result) mix(a(4),uint64_t(result)*(api=="MultiByteToWideChar"?2:1));
    if (api=="WideCharToMultiByte") mix(a(7),4);
} else if (api=="GetModuleFileNameA" || api=="GetModuleFileNameW") {
    if (result && result<a(2)) mix(a(1),uint64_t(result+1)*(api=="GetModuleFileNameW"?2:1));
} else if (api=="FindFirstFileA" || api=="FindNextFileA") {
    if (api=="FindFirstFileA" ? result!=UINT32_MAX : result!=0) {
        const auto p = a(1);
        mix(p,320);
        const auto full = hash;
        for (unsigned i=0; i<3; ++i) {
            hash=14695981039346656037ULL;
            if (!i) { mix(p,4); mix(p+28,16); }
            else if (i==1) mix(p+4,24);
            else mix(p+44,276);
            std::fprintf(stderr,"S11_STACK PART %u %llu\n",i,(unsigned long long)hash);
        }
        hash=full;
        bytes=320;
    }
} else if (api=="GetCurrentDirectoryA" || api=="GetTempPathA") {
    if (result && result<a(0)) mix(a(1),result+1);
} else if (api=="GetSystemDirectoryA" || api=="GetWindowsDirectoryA") {
    if (result && result<a(1)) mix(a(0),result+1);
} else if (api=="ReadFile") {
    mix(a(3),4);
    if (result && a(3)) mix(a(1),rd32(a(3)));
} else if (api=="SetFilePointer") {
    mix(a(2),4);
} else if (api=="WSAStartup" || api=="ord115") {
    if (!result) mix(a(1),400);
} else if (api=="PeekMessageA") {
    if (result) mix(a(0),28);
} else if (api=="wsprintfA") {
    if (result<1024) mix(a(0),result+1);
} else if (api!="timeGetTime" && api!="GetFileType" && api!="RegCloseKey" && api!="DeleteFileA") {
    const auto &desc=tramps()[idx].desc;
    if (desc.find("user32.dll!")!=0 && desc.find("USER32.dll!")!=0 &&
        desc.find("ws2_32.dll!")!=0 && desc.find("WS2_32.dll!")!=0) return;
}
std::fprintf(stderr,"S11_STACK IO %s %u %u %u %u %u %u %llu %llu\n",
             tramps()[idx].desc.c_str(), thread, pop, result, get_last_error(),
             slot.bad_registers, slot.bad_stack+slot.bad_thread,
             (unsigned long long)bytes,(unsigned long long)hash);
