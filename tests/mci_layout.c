// Compile against the same i686 headers used for the WinMM import ledger.
#include <stddef.h>
#include <windows.h>
#include <mmsystem.h>
#define OFFSET(field,n) _Static_assert(offsetof(MCI_SYSINFO_PARMSA,field)==n,#field)
_Static_assert(sizeof(MCI_SYSINFO_PARMSA)==20,"MCI_SYSINFO_PARMSA");
OFFSET(dwCallback,0);
OFFSET(lpstrReturn,4);
OFFSET(dwRetSize,8);
OFFSET(dwNumber,12);
OFFSET(wDeviceType,16);
_Static_assert(MCI_ALL_DEVICE_ID==0xffffffffu && MCI_OPEN==0x803 &&
               MCI_CLOSE==0x804 && MCI_SYSINFO==0x810 && MCI_STATUS==0x814,"commands");
_Static_assert(MCI_NOTIFY==1 && MCI_WAIT==2 && MCI_SYSINFO_QUANTITY==0x100 &&
               MCI_SYSINFO_OPEN==0x200 && MCI_SYSINFO_NAME==0x400,"flags");
_Static_assert(MCIERR_INVALID_DEVICE_ID==257 && MCIERR_CANNOT_LOAD_DRIVER==266 &&
               MCIERR_PARAM_OVERFLOW==268 && MCIERR_MISSING_PARAMETER==273 &&
               MCIERR_UNSUPPORTED_FUNCTION==274 && MCIERR_OUTOFRANGE==282 &&
               MCIERR_FLAGS_NOT_COMPATIBLE==284 && MCIERR_NULL_PARAMETER_BLOCK==297,"errors");
