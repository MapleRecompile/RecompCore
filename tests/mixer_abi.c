// Compile with i686-w64-mingw32-gcc -fsyntax-only. Guest offsets are not host offsets.
#include <windows.h>
#include <mmsystem.h>
#include <stddef.h>
#define AT(T,F,N) _Static_assert(offsetof(T,F)==N,#T "." #F)
_Static_assert(sizeof(MIXERLINEA)==168 && sizeof(MIXERCONTROLA)==148,"mixer records");
_Static_assert(sizeof(MIXERLINECONTROLSA)==24 && sizeof(MIXERCONTROLDETAILS)==24,"requests");
AT(MIXERLINEA,dwLineID,12);
AT(MIXERLINEA,dwComponentType,24);
AT(MIXERLINEA,cControls,36);
AT(MIXERLINEA,Target,120);
AT(MIXERCONTROLA,Bounds,100);
AT(MIXERCONTROLA,Metrics,124);
AT(MIXERLINECONTROLSA,pamxctrl,20);
AT(MIXERCONTROLDETAILS,paDetails,20);
_Static_assert(MIXERCONTROL_CONTROLTYPE_VOLUME==0x50030001,"volume");
_Static_assert(MIXERCONTROL_CONTROLTYPE_MUTE==0x20010002,"mute");
_Static_assert(MIXERLINE_COMPONENTTYPE_SRC_WAVEOUT==0x1008,"PCM source");
