"""WinMM legacy registrations and generated PCM replacements."""
PCM_MIXER={
    'mciSendCommandA':('mci_command','Empty MCI installed/open quantity, close-all, unsupported notifications, invalid command targets and guarded parameter blocks. No playback.'),
    'mixerOpen':('open','Device zero and waveOut handle, unique handles, invalid flags and short output.'),
    'mixerClose':('close','Close one of two handles, stale handle rejection and shutdown cleanup.'),
    'mixerGetNumDevs':('count','One mixer tied to the live PCM output. No hardware enumeration.'),
    'mixerGetLineInfoA':('line_info','Destination, wave source, component, target and line ID, 168-byte record.'),
    'mixerGetLineControlsA':('controls','Uniform volume and mute by ID, type or full 148-byte record array.'),
    'mixerGetControlDetailsA':('get_details','Cross-handle state, closed handle rejection and reset to full scale.'),
    'mixerSetControlDetails':('set_details','Source and destination gain combined with waveOut volume, mute, invalid range.'),
}

AUDIO_PROBES={
    'auxGetNumDevs':(0,'m_auxGetNumDevs',0),
    'mixerGetNumDevs':(0,'m_mixerGetNumDevs',0),
    'mciSendCommandA':(4,'m_mciSendCommandA',266),
    'mixerOpen':(5,'mixer_no_driver',6),
    'mixerClose':(1,'m_mixerNoDriver',6),
    **{api:(3,'m_mixerNoDriver',6) for api in
       ('mixerGetControlDetailsA','mixerGetLineControlsA','mixerGetLineInfoA','mixerSetControlDetails')}}
