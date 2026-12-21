// Compile only with the same i686 headers as win32_signatures.py.
#include <stddef.h>
#include <windows.h>
#include <dbghelp.h>
#include <psapi.h>
#define OFFSET(T, field, n) _Static_assert(offsetof(T,field)==n,#T "." #field)
#define SIZE(T, n) _Static_assert(sizeof(T)==n,#T)
SIZE(void *,4);
SIZE(MINIDUMP_HEADER,32);
OFFSET(MINIDUMP_HEADER,StreamDirectoryRva,12);
SIZE(MINIDUMP_DIRECTORY,12);
OFFSET(MINIDUMP_DIRECTORY,Location,4);
SIZE(MINIDUMP_SYSTEM_INFO,56);
OFFSET(MINIDUMP_SYSTEM_INFO,MajorVersion,8);
OFFSET(MINIDUMP_SYSTEM_INFO,CSDVersionRva,24);
SIZE(MINIDUMP_MISC_INFO,24);
OFFSET(MINIDUMP_MISC_INFO,ProcessId,8);
SIZE(MINIDUMP_MODULE,108);
OFFSET(MINIDUMP_MODULE,SizeOfImage,8);
OFFSET(MINIDUMP_MODULE,ModuleNameRva,20);
OFFSET(MINIDUMP_MODULE_LIST,Modules,4);
OFFSET(MINIDUMP_STRING,Buffer,4);
_Static_assert(MINIDUMP_VERSION==42899 && MiniDumpNormal==0,"dump version and flags");
_Static_assert(SystemInfoStream==7 && MiscInfoStream==15 && ModuleListStream==4,"stream types");
_Static_assert(MINIDUMP_MISC1_PROCESS_ID==1,"guest PID flag");
_Static_assert((PROCESS_QUERY_INFORMATION|PROCESS_VM_READ)==0x410,"dump access");
_Static_assert((PROCESS_QUERY_INFORMATION|PROCESS_SET_QUOTA)==0x500,"trim access");
