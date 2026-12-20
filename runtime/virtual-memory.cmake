# Keep the allocation table in the main kernel unit. vm_regions().clear() still owns teardown.
set(vm_source "${CMAKE_CURRENT_LIST_DIR}/virtual-memory.inc")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${vm_source}")
file(READ "${vm_source}" vm_code)
snapshot_replace([=[struct VmRegion {
    uint32_t size = 0;
    bool committed = false;
};]=] [=[struct VmRegion {
    uint32_t size = 0;
    std::vector<uint8_t> pages, protection;
};]=])
string(FIND "${S4_KERNEL_CODE}" "void k_VirtualAlloc(X86 *c) {" vm_start)
string(FIND "${S4_KERNEL_CODE}" "// -------------------------------------------------------------------------\n// Files\n" vm_end)
if(vm_start LESS 0 OR vm_end LESS_EQUAL vm_start)
    message(FATAL_ERROR "Unexpected virtual memory handler boundaries")
endif()
math(EXPR vm_length "${vm_end}-${vm_start}")
string(SUBSTRING "${S4_KERNEL_CODE}" ${vm_start} ${vm_length} vm_old)
if(NOT vm_old MATCHES "void k_VirtualFree")
    message(FATAL_ERROR "VirtualFree missing from virtual memory section")
endif()
snapshot_replace("${vm_old}" "${vm_code}\n")
snapshot_replace("Commit state is tracked per region:" "Commit state is tracked per page:")

# Do not change the kit checkout or its registration order. The wide entry
# points delegate to the reservation table in the generated kernel unit.
string(APPEND S4_KERNEL_CODE [=[
bool core_query_reserved(uint32_t a, uint32_t out, uint32_t &end) {
    return core_vm_query(a, out, end);
}
uint32_t core_protect_reserved(uint32_t a, uint32_t n, uint32_t prot, uint32_t out) {
    return core_vm_protect(a, n, prot, out);
}
]=])
function(core_vm_wide)
    set(source "${POP_ROOT}/runtime/kernel32_wide.cpp")
    set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${source}")
    file(READ "${source}" S4_KERNEL_CODE)
    snapshot_replace([=[    uint32_t old = arg(c, 3);
    if (old && gm_valid(old, 4))
        wr32(old, 0x40);
    set_eax(c, 1);]=] [=[    set_eax(c, core_protect_reserved(arg(c, 0), arg(c, 1), arg(c, 2), arg(c, 3)));]=])
    snapshot_replace("    wr32(out, page);" [=[    if (core_query_reserved(address, out, end)) return 28;
    wr32(out, page);]=])
    snapshot_replace("namespace {" [=[bool core_query_reserved(uint32_t, uint32_t, uint32_t &);
uint32_t core_protect_reserved(uint32_t, uint32_t, uint32_t, uint32_t);
namespace {]=])
    string(REPLACE "#include \"../platform/" "#include \"${POP_ROOT}/platform/" S4_KERNEL_CODE "${S4_KERNEL_CODE}")
    set(wide "${CMAKE_BINARY_DIR}/generated/kernel32_wide.cpp")
    file(CONFIGURE OUTPUT "${wide}" CONTENT "${S4_KERNEL_CODE}" @ONLY)
    foreach(target IN ITEMS recomp_runtime recomp_runtime_testing)
        get_target_property(sources ${target} SOURCES)
        if(NOT "kernel32_wide.cpp" IN_LIST sources)
            message(FATAL_ERROR "Missing wide kernel source in ${target}")
        endif()
        list(REMOVE_ITEM sources "kernel32_wide.cpp")
        set_property(TARGET ${target} PROPERTY SOURCES "${sources};${wide}")
    endforeach()
endfunction()
core_vm_wide()
