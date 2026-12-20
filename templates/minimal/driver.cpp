static uint8_t memory[4096];
uint8_t *g_mem=memory;
const int recomp_resumable_stacks=1;
void recomp_callback_return(X86*) {}
extern "C" uint32_t evaluate(uint32_t n){
    X86 cpu{};
    cpu.r[R_EAX]=n;
    cpu.r[R_ESP]=512;
    fn_00401000(&cpu);
    return cpu.r[R_EAX];
}
