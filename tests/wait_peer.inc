// One extra worker in a disposable browser build. Use the actual guest
// thread bootstrap, dispatch, handoff and exit paths. Only its body is native.
struct S11Peer {
    uint32_t ready, proceed, mutex, thread;
    bool start, done;
};
static S11Peer s11_peer{};

static void s11_check(bool ok, unsigned line) {
    if (!ok) {
        std::fprintf(stderr,"S11 peer fixture failed at %u\n",line);
        std::abort();
    }
}
#define S11_CHECK(expr) s11_check((expr),__LINE__)

static void s11_call(X86 *caller, const char *api, uint32_t handle, uint32_t expected,
                     uint32_t second=0) {
    const auto target=imports_trampoline_for("kernel32.dll",api);
    const auto error=get_last_error();
    const auto thread=cur_thread();
    const unsigned count=second ? 4 : api[0]=='W' ? 2 : 1;
    const uint32_t sp=caller->r[R_ESP]-32;
    S11_CHECK(target && gm_valid(sp,32));
    uint32_t saved[8],frame[8]={caller->eip,second ? 2u : handle,
        second ? sp+20 : 0xffffffffu,1,0xffffffffu,handle,second,0x13579bdf};
    for (unsigned i=0;i<8;++i) {
        saved[i]=rd32(sp+4*i);
        wr32(sp+4*i,frame[i]);
    }
    X86 cpu=*caller;
    cpu.r[R_ESP]=sp;
    S11_CHECK(imports_dispatch(&cpu,target));
    S11_CHECK(cpu.r[R_EAX]==expected && cpu.eip==caller->eip && cpu.r[R_ESP]==sp+4+4*count);
    S11_CHECK(cur_thread()==thread && !thread->blocked && thread->wait_kind==W_NONE &&
              !thread->wait_n && !thread->has_deadline && get_last_error()==error);
    for (unsigned i=0;i<8;++i) {
        S11_CHECK(rd32(sp+4*i)==frame[i]);
        if (i!=R_EAX && i!=R_ESP) S11_CHECK(cpu.r[i]==caller->r[i]);
        wr32(sp+4*i,saved[i]);
    }
}

static void s11_spawn_if_waiting() {
    if (!s11_peer.start) return;
    s11_peer.start=false;
    auto t=cur_thread();
    S11_CHECK(t->is_main && t->blocked && t->wait_n==1 && t->wait_h[0]==s11_peer.ready);
    s11_peer.thread=guest_runtime_thread_create(0,s11_peer.ready);
    S11_CHECK(s11_peer.thread!=0);
}

static uint32_t s11_worker(GuestThread *t) {
    auto &p=s11_peer;
    S11_CHECK(t==cur_thread() && !t->is_main && t->teb!=threads()[0]->teb &&
              t->tls!=threads()[0]->tls && threads()[0]->blocked);
    set_last_error(0x1234);
    for (int i=0;i<2;++i) s11_call(&t->ctx,"WaitForSingleObject",p.mutex,0);
    S11_CHECK(handle_any(p.mutex)->owner_recursion==2);
    s11_call(&t->ctx,"SetEvent",p.ready,1);
    s11_call(&t->ctx,"WaitForSingleObject",p.proceed,0);
    S11_CHECK(!handle_any(p.proceed)->signalled && get_last_error()==0x1234);
    p.done=true;
    return 42;
}

void s11_start_peer(X86 *caller) {
    auto &p=s11_peer;
    if (p.ready) return;
    auto t=cur_thread();
    S11_CHECK(t->is_main && threads().size()==1 && !t->blocked);
    std::fprintf(stderr,"S11_PEER begin\n");
    const auto error=get_last_error(), result=t->wait_result;
    const double slice=t->slice_started;
    p.ready=handle_new(H_EVENT);
    p.proceed=handle_new(H_EVENT);
    p.mutex=handle_new(H_MUTEX);
    set_last_error(0x5678);
    p.start=true;
    s11_call(caller,"WaitForSingleObject",p.ready,0);
    S11_CHECK(!handle_any(p.ready)->signalled && guest_runtime_thread_alive(p.thread));
    auto worker=threads().at(1);
    S11_CHECK(worker->blocked && worker->wait_n==1 && worker->wait_h[0]==p.proceed);
    s11_call(caller,"SetEvent",p.proceed,1);
    s11_call(caller,"WaitForMultipleObjects",p.thread,128,p.mutex);
    S11_CHECK(p.done && !guest_runtime_thread_alive(p.thread) && worker->finished &&
              worker->exit_cleanup_done && handle_any(p.thread)->exit_code==42);
    auto lock=handle_any(p.mutex);
    S11_CHECK(!lock->abandoned && lock->owner_tid==t->id && lock->owner_recursion==1);
    s11_call(caller,"ReleaseMutex",p.mutex,1);
    S11_CHECK(!lock->owner_tid && !lock->owner_recursion && get_last_error()==0x5678);
    for (auto h:{p.thread,p.mutex,p.ready,p.proceed}) S11_CHECK(win32_close_handle(h));
    // A retained roster entry changes all later single-thread checkpoints.
    // Only detach this fixture slot after exit cleanup and baton handoff.
    // Keep worker storage alive for the detached host thread until VM teardown.
    {
        std::lock_guard<std::mutex> guard(g_sched_m);
        S11_CHECK(threads().size()==2 && threads().back()==worker && worker->finished &&
                  g_baton==t->index);
        threads().pop_back();
        t->slice_started=slice;
    }
    set_last_error(error);
    t->wait_result=result;
    std::fprintf(stderr,"S11_PEER end\n");
}
#undef S11_CHECK
