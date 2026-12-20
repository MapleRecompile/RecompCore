# Use the live waveOut handle table in the pinned kit translation unit.
set(wave_source "${POP_ROOT}/dx/waveout.cpp")
file(READ "${wave_source}" wave_code)
foreach(anchor IN ITEMS "void num_devices(X86 *c) {" "W(waveOutGetNumDevs, 0, num_devices)")
    string(FIND "${wave_code}" "${anchor}" first)
    string(FIND "${wave_code}" "${anchor}" last REVERSE)
    if(first LESS 0 OR NOT first EQUAL last)
        message(FATAL_ERROR "Unexpected waveOut implementation")
    endif()
endforeach()
string(REPLACE "void num_devices(X86 *c) {" [=[void wave_device_id(X86 *c) {
    const auto out = arg(c, 1);
    if (!get(arg(c, 0))) return set_eax(c, 5); // MMSYSERR_INVALHANDLE
    if (!out || !gm_valid(out, 4)) return set_eax(c, 11); // MMSYSERR_INVALPARAM
    wr32(out, 0); // The same single PCM endpoint reported by num_devices.
    set_eax(c, 0);
}
void num_devices(X86 *c) {]=] wave_code "${wave_code}")
string(REPLACE "W(waveOutGetNumDevs, 0, num_devices)"
               "W(waveOutGetID, 2, wave_device_id), W(waveOutGetNumDevs, 0, num_devices)"
               wave_code "${wave_code}")
set(mixer_source "${CMAKE_CURRENT_LIST_DIR}/wave-mixer.inc")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${mixer_source}")
file(READ "${mixer_source}" mixer_code)
foreach(anchor IN ITEMS "int gain(const Wave &w) {" "w.volume >> 16) / 65535.0" "void waveout_shutdown() {")
    string(FIND "${wave_code}" "${anchor}" first)
    string(FIND "${wave_code}" "${anchor}" last REVERSE)
    if(first LESS 0 OR NOT first EQUAL last)
        message(FATAL_ERROR "Unexpected waveOut mixer seam: ${anchor}")
    endif()
endforeach()
string(REPLACE "int gain(const Wave &w) {" "${mixer_code}\nint gain(const Wave &w) {" wave_code "${wave_code}")
string(REPLACE "w.volume >> 16) / 65535.0" "w.volume >> 16) / 65535.0 * pcm_mixer::scale()" wave_code "${wave_code}")
string(REPLACE "void waveout_shutdown() {" "void waveout_shutdown() {\n    pcm_mixer::reset();" wave_code "${wave_code}")
string(APPEND wave_code [=[
const ImportShim *v083_pcm_routes(unsigned &count) {
    count=std::size(pcm_mixer::routes);
    return pcm_mixer::routes;
}
]=])
file(CONFIGURE OUTPUT "${CMAKE_BINARY_DIR}/generated/s4_waveout.cpp" CONTENT "${wave_code}" @ONLY)
