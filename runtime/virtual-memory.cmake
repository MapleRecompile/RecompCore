# Replace only the two guest handlers. vm_regions().clear() still owns teardown.
set(vm_source "${CMAKE_CURRENT_LIST_DIR}/virtual-memory.inc")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${vm_source}")
file(READ "${vm_source}" vm_code)
snapshot_replace([=[struct VmRegion {
    uint32_t size = 0;
    bool committed = false;
};]=] [=[struct VmRegion {
    uint32_t size = 0;
    std::vector<uint8_t> pages;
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
