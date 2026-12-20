// Private browser fixture. The caller has not created workers yet. Save the
// guest scratch frame and issue real stdcall imports on a copy of the CPU.
void s11_resume(X86 *caller) {
    static bool tested=false;
    if (tested) return;
    tested=true;
    GuestThread *t=cur_thread();
    if (!t->is_main || threads().size()!=1 || t->blocked) std::abort();
    const auto next=g_next_handle, error=get_last_error(), result=t->wait_result;
    const auto single=imports_trampoline_for("kernel32.dll","WaitForSingleObject");
    const auto multiple=imports_trampoline_for("kernel32.dll","WaitForMultipleObjects");
    if (!single || !multiple) std::abort();
    const uint32_t sp=caller->r[R_ESP]-32;
    if (!gm_valid(sp,32)) std::abort();
    uint32_t saved[8];
    for (unsigned i=0;i<8;++i) saved[i]=rd32(sp+4*i);
    const auto a=handle_new(H_EVENT), b=handle_new(H_EVENT);
    for (unsigned mode=1;mode<=4;++mode) {
        const bool multi=mode==2 || mode==3;
        const uint32_t count=multi ? 4 : 2;
        handles()[a].signalled=false;
        handles()[b].signalled=false;
        X86 cpu=*caller;
        cpu.r[R_ESP]=sp;
        wr32(sp,caller->eip);
        wr32(sp+4,multi ? 2 : a);
        wr32(sp+8,multi ? sp+20 : mode==4 ? 60000 : 0xffffffffu);
        wr32(sp+12,mode==3);
        wr32(sp+16,0xffffffffu);
        wr32(sp+20,a);
        wr32(sp+24,b);
        wr32(sp+28,0x13579bdf);
        uint32_t frame[8];
        for (unsigned i=0;i<8;++i) frame[i]=rd32(sp+4*i);
        s11_resume_mode=mode;
        if (!imports_dispatch(&cpu,multi ? multiple : single)) std::abort();
        const unsigned expected=mode==2 ? 1 : mode==4 ? 258 : 0;
        if (s11_resume_mode || cpu.r[R_EAX]!=expected || cpu.eip!=caller->eip ||
            cpu.r[R_ESP]!=sp+4+4*count || cur_thread()!=t || t->blocked ||
            t->wait_result!=expected || t->wait_kind!=W_NONE || t->wait_n ||
            t->has_deadline || get_last_error()!=error ||
            handles()[a].signalled || handles()[b].signalled) std::abort();
        for (unsigned i=0;i<8;++i) {
            if (rd32(sp+4*i)!=frame[i]) std::abort();
            if (i!=R_EAX && i!=R_ESP && cpu.r[i]!=caller->r[i]) std::abort();
        }
    }
    for (unsigned i=0;i<8;++i) wr32(sp+4*i,saved[i]);
    handles().erase(a);
    handles().erase(b);
    g_next_handle=next;
    t->wait_result=result;
}
