// Private offline build only. No guest addresses or register values leave the worker.
// Nothing here may retain a trampoline reference across a callback or own memory
// during guest exception unwinding.
struct S11Counts {
    uint32_t entered, returned, bad_stack, bad_registers, bad_thread;
    uint32_t cleanup;
};
static S11Counts s11_slots[TRAMP_MAX];
struct S11Frame {
    unsigned idx;
    uint32_t sp, pc, bx, bp, si, di, thread;
    S11Frame(unsigned i,X86 *c) : idx(i), sp(c->r[R_ESP]), pc(rd32(sp)),
        bx(c->r[R_EBX]), bp(c->r[R_EBP]), si(c->r[R_ESI]), di(c->r[R_EDI]),
        thread(guest_current_thread_id()) {
        ++s11_slots[idx].entered;
    }
    void check(X86 *c) const {
        auto &slot=s11_slots[idx];
        const uint32_t pop=c->r[R_ESP]-sp;
        if (c->eip!=pc || rd32(sp)!=pc || (slot.returned && slot.cleanup!=pop))
            ++slot.bad_stack;
        if (bx!=c->r[R_EBX] || bp!=c->r[R_EBP] || si!=c->r[R_ESI] || di!=c->r[R_EDI])
            ++slot.bad_registers;
        if (thread!=guest_current_thread_id()) ++slot.bad_thread;
        slot.cleanup=pop;
        ++slot.returned;
    }
};
