"""Rebuild per-interface evidence from startup reports, offline gameplay and local imports."""
import argparse
import csv
import json
import re
import sys
import subprocess
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.path.insert(0,str(ROOT))
from tools.api_matrix import bf_imports, maple_imports, inventory, enrich
from tools.api_summary import report
from tools import maple_lifecycle
from tools.boot_evidence import REFERENCE as STARTUP_REFERENCE
from tools.scene_calls import events
from recompcore.registry import BF_MATH_CALLBACKS
from tools import maple_aux,maple_flash
from tools.maple_exports import MODULES as MAPLE_COM_DLLS


def check_kernel(project):
    from tools.sync_web import render
    boot=(project/'web/boot.mjs').read_text()
    scheduler=(project/'web/threads.mjs').read_text()
    if scheduler.count(render('wait','    '))!=1:
        raise ValueError('stale ReBF2 wait scheduler')
    if (project/'web/strings.mjs').read_text().count(render('strings'))!=1:
        raise ValueError('stale ReBF2 guest strings')
    if boot.count('value=coreClock(view,s,a,start)')!=5 or boot.count('value=coreByteOperation(guest,s,a,b,c)')!=2:
        raise ValueError('different guest CRT or clock routes')
    for marker in (render('kernel'),render('win32'),render('crt'),render('system_parameters'),'const kernelState=coreKernelState(view,teb)',
                   'const {handles}=kernelState','const pool=guestHeap(guest.length,!!options.save)',
                   'coreMemory(guest,pool,kernelState.setLastError)',
                   'new CoreTLS(()=>threads.id,kernelState.setLastError)',
                   'coreKernelHandles({handles,next:kernelState.next,threads,pid,view,',
                   "case 'GetLastError':value=kernelState.getLastError();break",
                   "case 'SetLastError':kernelState.setLastError(a);n=1;break"):
        if boot.count(marker)!=1:raise ValueError('stale ReBF2 kernel binding '+marker[:60])
    subprocess.run(['node',ROOT/'tests/kernel_state.mjs'],check=True,timeout=15)


def check_audio(project):
    import subprocess
    from recompcore.registry import bf_contracts
    registered=json.loads(subprocess.check_output(
        ['node','--input-type=module','-e',
         "import {audioWords} from './web/audio.mjs';console.log(JSON.stringify(audioWords))"],
        cwd=project,timeout=15))
    expected={api:c.words for (dll,api),c in bf_contracts().items() if dll=='bf2openal.dll'}
    if registered!=expected:
        raise ValueError('OpenAL argument counts disagree with registry')


WAIT_SCOPE={
    'CloseHandle':(1,'Named and duplicated aliases, deferred thread retirement, last close, mapping close, heap and find rejection.'),
    'CreateEventA':(4,'Named auto-reset event, alias signalling and reuse.'),
    'CreateEventW':(4,'Reopen a named ANSI event through the wide entry. Names already decoded.'),
    'CreateMutexA':(3,'Initial ownership, named alias and release through the alias.'),
    'OpenEventW':(3,'Decoded event name, missing and wrong type, distinct aliases, blocked wake and last close. No access control.'),
    'GetExitCodeThread':(2,'Active, finished and closed during simulated yield, invalid output rejected before yield. Real thread handles only.'),
    'OpenMutexA':(3,'Missing name, event collision and independent mutex alias. Names already decoded.'),
    'CreateSemaphoreA':(4,'Invalid counts, name collision and shared count on reopen.'),
    'ReleaseSemaphore':(3,'Overflow, invalid count or output, prior count, atomic wait-all and deadline.'),
    'SetEvent':(1,'Manual and auto reset, blocked waiter reservation and invalid handles.'),
    'ResetEvent':(1,'Reset after wake, manual signal clearing and invalid handles.'),
    'ReleaseMutex':(1,'Non-owner, invalid handle, recursive release and final handoff.'),
    'WaitForSingleObject':(2,'Immediate success, timeout, invalid handle and deferred selection.'),
    'WaitForMultipleObjects':(4,'Reject truncated arrays and invalid object types before consuming any signal. Wait-any and atomic wait-all.'),
    'FindClose':(1,'Find handle retirement, wrong object type and double close.'),
    'HeapCreate':(3,'Distinct private heap handle and retirement. No heap storage audit.'),
    'GetProcessHeap':(0,'Process heap identity survives rejected CloseHandle and HeapDestroy.'),
    'HeapDestroy':(1,'Private heap retirement, process heap rejection, wrong type and double close.'),
}


def attach_tls_contracts(rows):
    widths={'TlsAlloc':0,'TlsGetValue':1,'TlsSetValue':2,'TlsFree':1,'GetLastError':0,'SetLastError':1}
    pending=widths.copy()
    for row in rows:
        api=row['api']
        if row['project']!='ReMaple' or row['dll']!='kernel32.dll' or api not in widths:continue
        width=pending.pop(api,None)
        handler='k_'+api
        suite='system' if api.startswith('Tls') else 'contracts'
        if (width is None or row.get('project_bindings') or row.get('duplicate')
                or row.get('convention')!='stdcall' or row.get('words')!=width
                or row.get('argument_bits')!=[32]*width or row.get('status')=='conflict'
                or row.get('implementation')!='kernel32.cpp::'+handler
                or row.get('isolated')!=suite+'::'+handler):
            raise ValueError('unexpected TLS registration '+api)
        row['isolated']+=' + tls::'+handler
        if suite=='contracts':
            row['scope']='Full DWORD error cell, zero on new thread and isolation across two threads with interleaved TLS calls.'
            continue
        row['tls_location']='generated/s4_kernel32.cpp via runtime/tls.cmake'
        row['scope']+=' Fresh Core Wasm: 64 slots, two threads, LastError, invalid and recycled slots, contended fallback.'
    if pending:raise ValueError(('missing TLS handlers',sorted(pending)))


THREAD_HANDLES={
    'DuplicateHandle':(7,'duplicate_current_thread','Current process, same access, non-inheritable thread and sync aliases. Close-source for real handles. No file duplication.'),
    'SetThreadPriority':(2,'set_media_thread_priority','Live thread aliases and expired targets. Normal priority only.'),
    'CreateThread':(6,None,'Failed host spawn retires the unpublished handle.'),
    'ResumeThread':(1,None,'Previous count and final resume via a duplicated thread handle.'),
    'SuspendThread':(1,None,'Nested suspension via alias and closed primary rejection.'),
}


def attach_thread_handles(rows):
    pending=THREAD_HANDLES.copy()
    for row in rows:
        api=row['api']
        if row['project']!='ReMaple' or row['dll']!='kernel32.dll' or api not in THREAD_HANDLES:continue
        if api not in pending:raise ValueError('repeated thread handler '+api)
        words,adapter,scope=pending.pop(api)
        entries=row.get('project_bindings',[])
        handler=adapter or 'k_'+api
        prior=('compat' if adapter else 'io')+'::'+handler
        if adapter:
            valid=(len(entries)==1 and entries[0].get('source')=='runtime/startup.cpp'
                   and entries[0].get('handler')==adapter and entries[0].get('arguments')==str(words))
        else:
            valid=not entries and row.get('implementation')=='kernel32.cpp::'+handler
        if (not valid or row.get('isolated')!=prior or row.get('duplicate') or row.get('status')=='conflict'
                or row.get('words')!=words or row.get('argument_bits')!=[32]*words
                or row.get('convention')!='stdcall'):
            raise ValueError('unexpected thread handle registration '+api)
        row['wait_location']='generated/s4_kernel32.cpp via runtime/thread-handles.cmake'
        row['isolated']+=' + wait::'+handler
        row['scope']+=' Core waits enabled, simulated scheduler. '+scope
    if pending:raise ValueError(('missing thread handle handlers',sorted(pending)))


def attach_wait_contracts(rows):
    seen=set()
    for row in rows:
        api=row['api']
        if row['project']!='ReMaple' or row['dll']!='kernel32.dll' or api not in WAIT_SCOPE:
            continue
        words,scope=WAIT_SCOPE[api]
        bindings=row.get('project_bindings',[])
        handler='k_'+api
        source='kernel32_wide.cpp' if api=='CreateEventW' else 'kernel32.cpp'
        if api=='OpenEventW':
            valid=not bindings and not row.get('implementation') and not row.get('candidate')
        elif api=='OpenMutexA':
            handler='open_mutex_ansi'
            valid=(len(bindings)==1 and bindings[0].get('handler')==handler
                   and bindings[0].get('source')=='runtime/startup.cpp')
        else:
            valid=not bindings and row.get('implementation')==source+'::'+handler
        if (not valid or row.get('status')=='conflict' or row.get('duplicate')
                or row.get('words')!=words or row.get('convention')!='stdcall' or api in seen):
            raise ValueError('unexpected wait registration '+api)
        seen.add(api)
        old=row.get('isolated')
        row['isolated']='wait::'+handler
        row['scope']='Fresh Core Wasm only. '+scope
        if old:
            row['scope']+=' Original kit fixture: '+old+'.'
        row['wait_location']='generated/s4_kernel32.cpp via runtime/wait.cmake'
        if api=='GetExitCodeThread':
            row.pop('abi_only',None)
            row.update(error='FALSE',thread='guest',browser='none',blocking=True)
        if api in ('OpenMutexA','OpenEventW','HeapDestroy','FindClose'):
            row.update(error='NULL' if api.startswith('Open') else 'FALSE',thread='guest',
                       browser='filesystem' if api=='FindClose' else 'none',blocking=False)
    if seen!=WAIT_SCOPE.keys():
        raise ValueError(('missing wait registrations',sorted(WAIT_SCOPE.keys()-seen)))


HEAP_SCOPE={
    'GetProcessHeap':(0,'Process heap identity and rejection of private blocks.'),
    'HeapCreate':(3,'Page rounding, fixed reservation, shared growable arena and invalid sizes.'),
    'HeapDestroy':(1,'Private block reclamation, process heap rejection and repeated destroy.'),
    'HeapAlloc':(3,'Zero fill, zero size, region boundaries and fixed heap allocation ceiling.'),
    'HeapReAlloc':(4,'In-place growth, shrink, move, zero fill, ownership and failure preservation.'),
    'HeapFree':(3,'Cross-heap and repeated free rejection, coalescing within reservations.'),
    'HeapSize':(3,'Requested size after resize, zero size and wrong heap rejection.'),
}


def attach_heap_contracts(rows):
    seen=set()
    for row in rows:
        api=row['api']
        if row['project']!='ReMaple' or row['dll']!='kernel32.dll' or api not in HEAP_SCOPE:
            continue
        words,scope=HEAP_SCOPE[api]
        handler='k_'+api
        if (api in seen or row.get('implementation')!='kernel32.cpp::'+handler
                or row.get('project_bindings') or row.get('duplicate') or row.get('status') in ('stub','conflict')
                or row.get('convention')!='stdcall' or row.get('words')!=words):
            raise ValueError('unexpected heap registration '+api)
        seen.add(api)
        row.update(isolated='heap::'+handler,scope='Fresh Core Wasm only. '+scope)
        if api!='GetProcessHeap':
            row['heap_location']='generated/s4_kernel32.cpp + memory.cpp via runtime/heap-kernel.cmake + heap-owner.cmake'
    if seen!=HEAP_SCOPE.keys():
        raise ValueError(('missing heap registrations',sorted(HEAP_SCOPE.keys()-seen)))


def attach_environment_contracts(rows):
    expected={'GetEnvironmentStrings':0,'GetEnvironmentStringsW':0,
              'FreeEnvironmentStringsA':1,'FreeEnvironmentStringsW':1,
              'GetEnvironmentVariableA':3,'SetEnvironmentVariableA':2}
    for row in rows:
        api=row['api']
        if row['project']!='ReMaple' or row['dll']!='kernel32.dll' or api not in expected:
            continue
        release=api.startswith('Free')
        kit='k_FreeEnvironmentStrings' if release else 'k_'+api
        if (row.get('implementation')!='kernel32.cpp::'+kit or row.get('project_bindings')
                or row.get('duplicate') or row.get('status') in ('stub','conflict')
                or row.get('convention')!='stdcall' or row.get('words')!=expected[api]):
            raise ValueError('unexpected environment registration '+api)
        expected.pop(api)
        if api.endswith('VariableA'):
            row.update(isolated='environment::'+kit,blocking=False,thread='guest',browser='none',
                       error='FALSE' if api.startswith('Set') else 'zero or required length',
                       scope='Case-insensitive lookup, short buffer, invalid key and deletion. Startup allowlist exercised in compat.')
            continue
        wide=api.endswith('W')
        handler=('release_' if release else '')+'environment_snapshot<'+str(wide).lower()+'>'
        row.update(isolated='environment::'+handler,blocking=False,thread='guest',browser='none',
                   environment_location='generated/s4_kernel32.cpp::'+handler+' via runtime/environment-snapshots.inc',
                   error='FALSE' if release else 'NULL',
                   scope=('Independent snapshot release, width mismatch, interior pointer and double free.'
                          if release else 'Independent guest blocks, double terminator, mutation isolation and allocation failure.'))
    if expected:
        raise ValueError(('missing environment registrations',sorted(expected)))


NAMED_MAPPINGS={
    'OpenFileMappingA':(3,'open_mapping_a','ANSI open, independent close, missing name and null input.'),
    'OpenFileMappingW':(3,'open_mapping_w','Wide open after final handle close with live view, access and invalid input.'),
    'FlushViewOfFile':(2,'flush_view','Read-only view range validation including padding, stale addresses and overflow. No writeback.')}


def attach_named_mappings(rows):
    pending=set(NAMED_MAPPINGS)
    for row in rows:
        api=row['api']
        if row['project']!='ReMaple' or row['dll']!='kernel32.dll' or api not in NAMED_MAPPINGS:
            continue
        n,handler,detail=NAMED_MAPPINGS[api]
        entries=row.get('project_bindings',[])
        if (api not in pending or len(entries)!=1 or entries[0].get('source')!='runtime/resources/wz-mapping.cpp'
                or entries[0].get('handler')!=handler or entries[0].get('arguments')!=str(n)
                or row.get('duplicate') or row.get('status') in ('conflict','stub') or row.get('words')!=n
                or row.get('convention')!='stdcall'):
            raise ValueError('unexpected named mapping '+api)
        row.update(isolated='io::'+handler,scope='Read-only WZ mappings only. '+detail,
                   error='FALSE' if api=='FlushViewOfFile' else 'NULL',blocking=False,thread='guest',browser='none')
        pending.remove(api)
    if pending:
        raise ValueError('missing named mapping registrations')


def attach_mapping_contracts(rows,io,kernel):
    import hashlib
    vectors=(ROOT/'tests/mapping_cases.json').read_bytes()
    digest=hashlib.sha256(vectors).hexdigest()
    if io.get('mapping_vectors')!=digest or kernel.get('mapping_vectors')!=digest:
        raise ValueError('file mapping vectors differ')
    cases=json.loads(vectors)
    minimum={'CreateFileMappingA':len(cases),
             'MapViewOfFile':sum(not high and limit<=65547 for high,limit,*_ in cases),
             'UnmapViewOfFile':sum(case[-1]==0 for case in cases)}
    for api,count in minimum.items():
        observed=kernel.get('counts',{}).get('kernel32.dll!'+api)
        if type(observed) is not int or observed<count:
            raise ValueError('incomplete mapping calls '+api)
    expected={'CreateFileMappingA':(6,'create_mapping'),'MapViewOfFile':(5,'map_view'),
              'UnmapViewOfFile':(1,'unmap_view')}
    pending={(p,k) for p in ('ReBF2','ReMaple') for k in expected}
    for row in rows:
        api=row['api']
        key=row['project'],api
        if row['dll']!='kernel32.dll' or key not in pending:
            continue
        words,handler=expected[api]
        if (row.get('words')!=words or row.get('convention')!='stdcall' or row.get('duplicate')
                or row.get('status')=='conflict' or not row.get('isolated')):
            raise ValueError('changed file mapping ABI '+api)
        if row['project']=='ReMaple':
            bindings=row.get('project_bindings',[])
            if (len(bindings)!=1 or bindings[0].get('source')!='runtime/resources/wz-mapping.cpp'
                    or bindings[0].get('handler')!=handler or bindings[0].get('arguments')!=str(words)
                    or row['isolated']!='io::'+handler):
                raise ValueError('changed archive binding '+api)
        elif row.get('candidate')!='web/boot.mjs' or not row['isolated'].startswith('kernel_dispatch.mjs'):
            raise ValueError('changed mapping dispatcher '+api)
        pending.remove(key)
        if key==('ReMaple','CreateFileMappingA'):
            row['scope']+=' Named creation, cross-width reopen, first size retained and backing descriptor closed on last release.'
        row['scope']+=' Shared read-only mapping matrix with '+str(len(cases))+' cases across ReBF2 and ReMaple native/Wasm.'
    if pending:
        raise ValueError('missing mapping contracts')


def attach_vm_contracts(rows,vm,fixture):
    if (not re.fullmatch('[0-9a-f]{64}',vm.get('vectors','')) or
            vm['vectors']!=fixture.get('vectors') or (fixture.get('allocs'),fixture.get('frees'))!=(130,126)):
        raise ValueError('VM traces differ')
    expected={(project,api) for project in ('ReBF2','ReMaple') for api in ('VirtualAlloc','VirtualFree')}
    for row in rows:
        key=row['project'],row['api']
        if row['dll']!='kernel32.dll' or key not in expected:
            continue
        alloc=row['api']=='VirtualAlloc'
        if (row.get('convention')!='stdcall' or row.get('words')!=(4 if alloc else 3)
                or not row.get('isolated') or row.get('duplicate') or row.get('status')=='conflict'):
            raise ValueError('VM handler drift '+row['api'])
        expected.remove(key)
        if row['project']=='ReMaple':
            row['vm_location']='generated/s4_kernel32.cpp via runtime/virtual-memory.cmake'
            if alloc:
                row['scope']+=' Paired VM option replays match reserve and commit records in audio and fourth-job scenes.'
            row['scope']+=' Fresh Core heap with V083_CORE_VM enabled.'
        row['scope']+=' PAGE_READWRITE trace against JS, linked ReBF2 and ReMaple native/Wasm, including page bytes and LastError.'
        row['isolated']+=' + vm parity ('+str(fixture['allocs' if alloc else 'frees'])+')'
    if expected:
        raise ValueError('missing VM handlers '+str(sorted(expected)))


CLIPBOARD={
    'GlobalAlloc':('allocate',2,'NULL','Movable guest block and first lock.'),
    'GlobalFree':('free_block',1,'input handle','Clipboard-owned handle rejected.'),
    'GlobalLock':('lock_block',1,'NULL','Nested lock, preserved ANSI data and stale handle.'),
    'GlobalUnlock':('unlock_block',1,'FALSE with nonzero LastError','Last lock and excess unlock with LastError.'),
    'OpenClipboard':('open',1,'FALSE','Exclusive open and reopen by another window.'),
    'CloseClipboard':('close',0,'FALSE','Close and retain transferred text.'),
    'EmptyClipboard':('empty',0,'FALSE','Open required, transfer ownership and release previous text.'),
    'SetClipboardData':('set_text',2,'NULL','Reject locked text and wrong format, then transfer CF_TEXT.'),
    'GetClipboardData':('get_text',1,'NULL','Read transferred handle only while open.'),
    'IsClipboardFormatAvailable':('available',1,'FALSE','CF_TEXT presence before and after empty.'),
}


def clipboard_key(api):
    return ('kernel32.dll!' if api.startswith('Global') else 'user32.dll!')+api


OLE_ROUTES={
    'GlobalSize':('global_size',1,'zero, invalid handle sets 6','Fixed and movable guest blocks.'),
    'OleInitialize':('initialize_sta',1,'E_INVALIDARG','Shared STA count with CoInitialize, nested S_FALSE.'),
    'OleUninitialize':('uninitialize_sta',0,'unbalanced call rejected','Shared STA count with CoUninitialize.'),
    'CoTaskMemAlloc':('guest_ole::task_alloc',1,'NULL','Guest heap only.'),
    'CoTaskMemFree':('guest_ole::task_free',1,'NULL ignored','Guest heap only.'),
    'CoTaskMemRealloc':('guest_ole::task_resize',2,'NULL, old allocation preserved on OOM','Guest heap, zero frees non-null.'),
    'CreateStreamOnHGlobal':('guest_ole::create',3,'HRESULT','Movable or new block, low 32-bit sizes, internal CopyTo, no region locks.'),
    'GetHGlobalFromStream':('guest_ole::global_handle',2,'HRESULT','Live local streams and clones.'),
    'OleRun':('guest_ole::run',1,'HRESULT','IRunnableObject Run(NULL), Release, absent interface succeeds.'),
}


def attach_ole_routes(rows):
    pending=set(OLE_ROUTES)
    for row in rows:
        api=row['api']
        dll='kernel32.dll' if api=='GlobalSize' else 'ole32.dll'
        if row['project']!='ReMaple' or api not in OLE_ROUTES or row['dll']!=dll:
            continue
        handler,n,error,scope=OLE_ROUTES[api]
        source='runtime/startup.cpp' if handler.endswith('_sta') else 'runtime/clipboard.cpp'
        entries=row.get('project_bindings',[])
        if (api not in pending or row.get('duplicate') or len(entries)!=1
                or entries[0].get('source')!=source or entries[0].get('handler')!=handler
                or entries[0].get('arguments')!=str(n) or row.get('words')!=n
                or row.get('convention')!='stdcall' or row.get('argument_bits')!=[32]*n
                or row.get('status')=='conflict'):
            raise ValueError('unexpected OLE binding '+api)
        pending.remove(api)
        row.update(isolated='ole::'+handler,thread='guest',blocking=None if api=='OleRun' else False,
                   browser='none',error=error,scope='Guest continue_startup. '+scope)
    if pending:
        raise ValueError(('missing OLE bindings',sorted(pending)))


def attach_clipboard_contracts(rows):
    pending=set(CLIPBOARD)
    for row in rows:
        api=row['api']
        if row['project']!='ReMaple' or api not in pending or row['dll']+'!'+api!=clipboard_key(api):
            continue
        handler,words,error,scope=CLIPBOARD[api]
        entries=row.get('project_bindings',[])
        if (row.get('duplicate') or len(entries)!=1 or entries[0].get('source')!='runtime/clipboard.cpp'
                or entries[0].get('handler')!=handler or entries[0].get('arguments')!=str(words)
                or row.get('words')!=words or row.get('convention')!='stdcall' or row.get('status')=='conflict'):
            raise ValueError('clipboard override changed '+api)
        pending.remove(api)
        row.update(isolated='registration + io::'+handler,thread='guest',blocking=False,
                   browser='none',error=error,scope='Guest clipboard in continue_startup. '+scope)
    if pending:
        raise ValueError(('missing clipboard bindings',sorted(pending)))


def attach_page_attributes(rows,vm):
    if not re.fullmatch('[0-9a-f]{64}',vm.get('attributes','')):
        raise ValueError('missing virtual page trace')
    pending={'VirtualProtect':4,'VirtualQuery':3}
    for row in rows:
        api=row['api']
        if row['project']!='ReMaple' or row['dll']!='kernel32.dll' or api not in pending:
            continue
        if (row.get('duplicate') or row.get('words')!=pending.pop(api) or row.get('convention')!='stdcall'
                or row.get('implementation')!='kernel32_wide.cpp::k_'+api
                or row.get('project_bindings') or row.get('status')=='conflict'):
            raise ValueError('changed wide VM handler '+api)
        row['vm_location']='generated/kernel32_wide.cpp + s4_kernel32.cpp via runtime/virtual-memory.cmake'
        if api=='VirtualProtect':
            if row.pop('abi_only',None)!='io::k_VirtualProtect':
                raise ValueError('unverified legacy VirtualProtect')
            row.update(isolated='vm::k_VirtualProtect',error='FALSE (Core VM)',
                       scope='Legacy path reports fixed old protection. Fresh Core VM checks commitment and saves per-page attributes atomically. No fault enforcement.')
        else:
            if row.get('isolated')!='io::k_VirtualQuery':
                raise ValueError('unverified legacy VirtualQuery')
            row['isolated']+=' + vm::k_VirtualQuery'
            row['scope']+=' Fresh Core VM reports contiguous runs inside private reservations and clips adjacent heap ranges.'
    if pending:
        raise ValueError('missing wide VM bindings')


INPUT_WINDOWS={
    'GetDC':(1,'NULL','Acquire a simulated guest window DC.'),
    'ReleaseDC':(2,'zero','Forward owner and handle. Wrong owner rejected by simulated DC backend.'),
    'BeginPaint':(2,'NULL','Validate update and initialize 64 bytes with guest client dimensions. Simulated DC.'),
    'EndPaint':(2,'FALSE','Short structure, wrong owner and duplicate release with simulated DC.'),
    'ClientToScreen':(2,'always TRUE','Nested origin with negative coordinates, round trip through ScreenToClient.'),
    'GetSystemMetrics':(1,'zero or unknown index','Two simulated display sizes, 19-pixel caption, monitor count and unknown index.'),
    'LoadCursorA':(2,'synthetic handle','Stable distinct stock cursor handles, no host rendering.'),
    'SetCursor':(1,'previous cursor','Switch and clear guest cursor handles.'),
    'SetCursorPos':(2,'always TRUE','Signed coordinates read back through GetCursorPos.'),
}
INPUT_IME={
    'ImmGetOpenStatus':('get_open',1,'FALSE or closed'),
    'ImmGetConversionStatus':('get_conversion',3,'FALSE'),
    'ImmGetCompositionStringA':('get_string',4,'-1 or -2'),
    'ImmSetCompositionWindow':('set_composition_window',2,'FALSE'),
    'ImmSetCandidateWindow':('set_candidate',2,'FALSE'),
    'ImmGetCandidateWindow':('get_candidate',3,'FALSE'),
    'ImmGetCandidateListA':('candidate_list',4,'zero on failure or empty candidate page'),
}


WINDOW_ROUTES={
    'MessageBeep':('guest_windows::message_beep',1,'FALSE, ERROR_NOT_READY',
                   'Four alert tones, fallback, channel reuse, exhaustion and shutdown. Separate offline mixer rendering. No hardware playback check.'),
    'GetWindowTextA':('guest_windows::title',3,'zero','Truncated WM_GETTEXT, terminator and invalid output.'),
    'GetWindowTextLengthA':('guest_windows::title_length<false>',1,'zero','Cached title byte length, ASCII and UTF-8.'),
    'GetWindowTextLengthW':('guest_windows::title_length<true>',1,'zero','Cached UTF-16 title length including a surrogate pair.'),
    'GetDlgItem':('guest_windows::dialog_item',2,'NULL','Child identifier and missing child.'),
    'SendDlgItemMessageA':('guest_windows::send_item',5,'zero','Synchronous child delivery, message result and missing ID.'),
    'BringWindowToTop':('guest_windows::bring_top',1,'FALSE','Guest stacking order and invalid handle, no host activation.'),
    'MoveWindow':('guest_windows::move_window',6,'FALSE','Nested SetWindowPos frame, signed coordinates, redraw and callback.'),
    'EnumThreadWindows':('enum_thread',3,'FALSE','Early stop and destruction of a later window during callback.'),
    'IsWindowVisible':('is_visible',1,'predicate','Hidden ancestor, visible child and missing handle.'),
    'IsWindowEnabled':('is_enabled',1,'predicate','Disabled, enabled and invalid child.'),
    'EnableWindow':('enable_window',2,'previous disabled state','Child enable transitions and style bit. No WM_ENABLE notification.'),
    'GetActiveWindow':('get_active',0,'NULL','Read active window after failed foreground change.'),
    'GetForegroundWindow':('get_active',0,'NULL','Read active window after foreground change.'),
    'SetForegroundWindow':('foreground',1,'FALSE','Select other top-level window and reject stale handle.'),
    'SetFocus':('queue_set_focus',1,'previous focus','Child focus, invalid target and cross-thread restriction.'),
    'GetFocus':('queue_get_focus',0,'NULL','Shared keyboard focus across a thread group, detached and exited peers.'),
    'AttachThreadInput':('attach_thread_input',3,'FALSE, ERROR_INVALID_PARAMETER',
        'Window or pending-message queues in one guest desktop. Transitive focus sharing, key reset, detach, self, absent queue and exited thread. No journal hooks.'),
    'UnregisterClassW':('unregister_w',2,'FALSE','Live window rejection, wide lookup, removal and repeat.'),
    'CharUpperBuffA':('upper_buff_a',2,'processed bytes','Fixed length including NUL, Latin-1 letter and truncated guest range.'),
    'RegisterClassA':('u_RegisterClassA',1,'zero','Standard WNDCLASS registration followed by wide removal.'),
    'PostMessageA':('u_PostMessageA',4,'FALSE','Bad handle, queued child and quit message.'),
    'PostMessageW':('u_PostMessageA',4,'FALSE','Scalar alias to PostMessageA. Reject asynchronous text pointers.'),
    'GetMessageA':('u_GetMessageA',4,'-1','Filtered delivery, invalid HWND, quit, paint and no host. Simulated timer and input pumps.'),
    'SendMessageA':('u_SendMessageA',4,'message dependent','Scalar result and temporary UTF-16 WM_GETTEXT conversion.'),
    'GetDoubleClickTime':('u_GetDoubleClickTime',0,'none','Fixed 500 ms guest default.'),
    'SystemParametersInfoA':('u_SystemParametersInfoA',4,'FALSE','SPI_GETWORKAREA after resize and unknown action.'),
    'wvsprintfA':('u_wvsprintfA',3,'literal unknown specifier, stops at trailing percent','Guest argument pointer, string, padded hex, signed decimal, percent, empty and null output. Unknown format retains next argument. Valid destination capacity required.'),
}


from tools.winmm_routes import AUDIO_PROBES, PCM_MIXER


def attach_wave_routes(rows):
    pending=set(AUDIO_PROBES)|{'waveOutGetID'}
    for row in rows:
        api=row['api']
        if row['project']!='ReMaple' or row['dll']!='winmm.dll' or api not in pending:
            continue
        pending.remove(api)
        n,handler,result=AUDIO_PROBES.get(api,(2,'wave_device_id',None))
        bindings=row.get('project_bindings',[])
        if api=='mixerOpen':
            valid=(row.get('replaced_words')==6 and len(bindings)==1
                   and bindings[0].get('handler')==handler and bindings[0].get('arguments')=='5'
                   and bindings[0].get('source')=='backends/audio/miles.cpp')
        elif handler=='no_audio_device_id':
            valid=(row.get('wasm_winmm') and row.get('implementation')=='misc.cpp::nullptr'
                   and row.get('status')=='stub' and len(bindings)==1 and bindings[0].get('handler')==handler
                   and bindings[0].get('arguments')==str(n) and bindings[0].get('source')=='backends/audio/miles.cpp')
        elif api=='waveOutGetID':
            valid=not bindings and not row.get('implementation')
        else:
            valid=not bindings and row.get('implementation')=='misc.cpp::'+handler
        if (not valid or row.get('convention')!='stdcall' or row.get('words')!=n
                or row.get('argument_bits')!=[32]*n or row.get('duplicate')
                or row.get('status')=='conflict' or (row.get('status')=='stub' and handler!='no_audio_device_id')):
            raise ValueError('unexpected WinMM probe '+api)
        row.update(blocking=False,thread='guest',browser='audio')
        if api in PCM_MIXER:
            name,scope=PCM_MIXER[api]
            row.pop('abi_only',None)
            row.update(mixer_location='generated/s4_waveout.cpp::pcm_mixer::'+name,
                       isolated='waveout::pcm_mixer::'+name,error={'auxGetNumDevs':'none','mixerGetNumDevs':'none','mciSendCommandA':'MCIERROR'}.get(api,'MMRESULT'),
                       scope='Fresh Core Wasm, simulated host audio. '+scope)
        elif api=='waveOutGetID':
            row.update(implementation='generated/s4_waveout.cpp::wave_device_id',
                       isolated='waveout::wave_device_id',error='MMRESULT',
                       scope='Fresh Core Wasm. PCM device zero, invalid or closed handles, output bounds and guards.')
        else:
            row.update(abi_only='waveout::'+handler,error='none' if not result else str(result),
                       scope=f'Fixed result {result} with no auxiliary device or MCI backend. No hardware behavior.')
    if pending:
        raise ValueError('missing WinMM probes '+str(sorted(pending)))


def attach_window_routes(rows):
    pending=set(WINDOW_ROUTES)
    for row in rows:
        api=row['api']
        if row['project']!='ReMaple' or row['dll']!='user32.dll' or api not in WINDOW_ROUTES:
            continue
        handler,n,error,scope=WINDOW_ROUTES[api]
        entries=row.get('project_bindings',[])
        if handler.startswith('guest_windows::'):
            valid=(len(entries)==1 and entries[0].get('handler')==handler
                   and entries[0].get('source')=='runtime/startup.cpp'
                   and entries[0].get('arguments')==str(n))
        else:
            if handler.startswith('u_'):
                source='user32.cpp'
            elif handler in ('upper_buff_a','unregister_w'):
                source='user32_wide.cpp'
            else:
                source='user32_vcl.cpp'
            base='user32.cpp::u_'+api if (handler.startswith('u_') and api!='PostMessageW'
                  or api in ('GetActiveWindow','GetForegroundWindow','SetForegroundWindow','SetFocus')) else None
            valid=not entries and row.get('implementation')==base
            if api in ('GetFocus','SetFocus','AttachThreadInput'):
                row['implementation']='generated/s6_user32_vcl.cpp::'+handler
            else:
                row['implementation']=source+'::'+handler
        if (not valid or api not in pending or row.get('duplicate') or row.get('status') in ('stub','conflict')
                or row.get('words')!=n or row.get('convention')!='stdcall' or row.get('argument_bits')!=[32]*n):
            raise ValueError('changed window registration '+api)
        pending.remove(api)
        callback=api in _CALLBACKS['ReMaple']['user32.dll']
        row.update(isolated='ui::'+handler,scope=scope,thread='guest',browser='audio' if api=='MessageBeep' else 'window',
                   error=error,blocking=None if callback else False)
    if pending:
        raise ValueError('missing window routes '+str(sorted(pending)))


def attach_input_contracts(rows):
    pending={('user32.dll',api) for api in INPUT_WINDOWS}|{('imm32.dll',api) for api in INPUT_IME}
    for row in rows:
        api=row['api']
        key=(row['dll'],api)
        if row['project']!='ReMaple' or key not in pending:
            continue
        pending.remove(key)
        entries=row.get('project_bindings',[])
        if key[0]=='imm32.dll':
            handler,words,error=INPUT_IME[api]
            entry=entries[0] if len(entries)==1 else {}
            evidence=entry.get('isolated',{})
            if (entry.get('source')!='backends/input/ime.cpp' or entry.get('handler')!=handler
                    or entry.get('arguments')!=str(words) or evidence.get('test')!='tools/s8/input.test.cpp'
                    or evidence.get('suite')!='input' or not evidence.get('scope')):
                raise ValueError('changed IME registration '+api)
            scope='Browser IME registration with simulated host. '+evidence['scope']
        else:
            words,error,scope=INPUT_WINDOWS[api]
            handler='u_'+api
            if entries or row.get('implementation')!='user32.cpp::'+handler:
                raise ValueError('changed User32 registration '+api)
        if (row.get('status')=='conflict' or row.get('duplicate') or row.get('convention')!='stdcall'
                or row.get('words')!=words or row.get('argument_bits')!=[32]*words):
            raise ValueError('changed input ABI '+api)
        row.update(error=error,blocking=False,thread='guest',browser='input' if api.startswith('Imm') else 'window',
                   scope=scope)
        row['isolated']='input::'+handler
    if pending:
        raise ValueError(('missing input bindings',sorted(pending)))


PROCESS_BINDINGS={
    'CreateIoCompletionPort':('create_guest_port',4,'Independent manual queues under the cooperative guest scheduler. No file association or concurrency throttling.'),
    'PostQueuedCompletionStatus':('post_guest_completion',4,'FIFO packets, LIFO waiter reservation, raw key and OVERLAPPED values, stale handle.'),
    'GetQueuedCompletionStatus':('get_guest_completion',5,'Poll, finite timeout, nested waits, wake on close, bounds and output preservation. Simulated scheduler.'),
    'TerminateThread':('end_current_guest_worker',2,'Current guest worker pseudo handle only. Reject main and peer termination. Simulated worker exit landing.'),
    'OpenProcess':('open_guest_process',3,'Single guest PID 1. Inherit flag, distinct access masks, invalid PID and close.'),
    'GetExitCodeProcess':('guest_process_status',2,'Live guest and pseudo handle, query permission, output range and closed handle.'),
    'TerminateProcess':('end_guest_process',2,'Guest exit through the original kit landing pad, denied or closed handle. Simulated scheduler.'),
    'FatalAppExitA':('guest_fatal_exit',2,'Headless diagnostic and unsuccessful guest exit. No host dialog.'),
    'SetConsoleCtrlHandler':('guest_console_handler',2,'Handler registration, duplicate removal and ignore flag. No control signal delivery.'),
    'MessageBoxA':('guest_dialog_ansi',4,'ANSI default button parity with kit, null strings and invalid address. Headless.'),
    'MessageBoxW':('guest_dialog_wide',4,'UTF-16 default button parity with kit, null strings and invalid address. Headless.')}


MEDIA_ENTRIES={
    ('dsound.dll','DirectSoundEnumerateA'):('backends/audio/miles.cpp','enumerate_default_sound',2,
        'Browser endpoint callback, null callback and allocation failure.'),
    ('msacm32.dll','acmDriverAddA'):('backends/audio/acm.cpp','driver_add',5,
        'Driver load callback, failed load and successful local registration.'),
    ('msacm32.dll','acmDriverDetailsA'):('backends/audio/acm.cpp','driver_details',3,
        'Short structure and MPEG Layer-3 description.'),
    ('msacm32.dll','acmDriverEnum'):('backends/audio/acm.cpp','driver_enum',3,
        'Default and local drivers, callback arguments and filtered enumeration.'),
    ('msacm32.dll','acmFormatEnumA'):('backends/audio/acm.cpp','format_enum',5,
        'Twenty supported formats, exact match and early callback stop.'),
    ('gdi32.dll','CreateFontA'):('backends/graphics/gdi-text.cpp','create_ansi',14,
        'LOGFONT height, weight and ASCII family forwarded to simulated wide call.'),
    ('user32.dll','DrawTextA'):('backends/graphics/gdi-text.cpp','draw_text_ansi',5,
        'Null-terminated text, simulated wide result and rejection of DT_MODIFYSTRING.'),
    ('user32.dll','CopyRect'):('runtime/startup.cpp','copy_rect',2,
        'Copy, overlapping regions and invalid rectangles.'),
    ('user32.dll','InflateRect'):('runtime/startup.cpp','adjust_rect<true>',3,
        'All edges, signed shrink and invalid rectangles.'),
}


def attach_media_entries(rows):
    pending=MEDIA_ENTRIES.copy()
    for row in rows:
        key=row['dll'],row['api']
        if row['project']!='ReMaple' or key not in pending:
            continue
        source,handler,n,scope=pending.pop(key)
        entries=row.get('project_bindings',[])
        if (row.get('duplicate') or row.get('status')=='conflict' or row.get('words')!=n
                or row.get('convention')!='stdcall' or row.get('argument_bits')!=[32]*n
                or len(entries)!=1 or entries[0].get('source')!=source
                or entries[0].get('handler')!=handler or entries[0].get('arguments')!=str(n)
                or row.get('opt_in') or row.get('abi_only')):
            raise ValueError('unexpected media registration '+row['api'])
        row.update(isolated='registration::'+handler,scope=scope)
    if pending:
        raise ValueError('missing media registrations '+str(sorted(pending)))


READONLY_BINDINGS={
    'CreateDirectoryA':(2,'readonly_create_a'),
    'CreateDirectoryW':(2,'readonly_create_w'),
    'RemoveDirectoryA':(1,'readonly_remove_a'),
    'RemoveDirectoryW':(1,'readonly_remove_w'),
    'SetFileAttributesA':(2,'readonly_set_a'),
    'SetFileAttributesW':(2,'readonly_set_w'),
    'GetFileAttributesExA':(3,'readonly_attributes_ex_a'),
    'GetFileInformationByHandle':(2,'readonly_handle_info'),
    'MoveFileW':(2,'move_readonly_wide'),
    'SetFileTime':(4,'set_readonly_file_time'),
    'mmioOpenA':(3,'readonly_mmio::open_file'),
    'mmioRead':(3,'readonly_mmio::read_file'),
    'mmioSeek':(3,'readonly_mmio::seek_file'),
    'mmioClose':(2,'readonly_mmio::close_file'),
    'mmioDescend':(4,'readonly_mmio::descend'),
    'mmioAscend':(3,'readonly_mmio::ascend'),
}


LEGACY_FILES={
    'OpenFile':('kernel32.dll',3,'legacy_files::open_file','HFILE_ERROR'),
    '_lopen':('kernel32.dll',2,'legacy_files::lopen','HFILE_ERROR'),
    'SetEndOfFile':('kernel32.dll',1,'legacy_files::truncate_file','FALSE'),
    'FlushFileBuffers':('kernel32.dll',1,'legacy_files::flush','FALSE'),
    'WriteFile':('kernel32.dll',5,'legacy_files::write_file','FALSE'),
    'WriteConsoleA':('kernel32.dll',5,'legacy_files::console_a','FALSE'),
    'WriteConsoleW':('kernel32.dll',5,'legacy_files::console_w','FALSE'),
    'GetConsoleMode':('kernel32.dll',2,'legacy_files::console_mode','FALSE'),
    'GetVolumeInformationW':('kernel32.dll',8,'legacy_files::volume','FALSE'),
    'GetDiskFreeSpaceExW':('kernel32.dll',4,'legacy_files::space','FALSE'),
    'GetTempFileNameA':('kernel32.dll',4,'legacy_files::temp_name','zero'),
    'SHGetSpecialFolderPathW':('shell32.dll',4,'legacy_files::special_folder','FALSE'),
    'SHGetFolderPathW':('shfolder.dll',5,'legacy_files::folder_path','HRESULT'),
    'PathFileExistsW':('shlwapi.dll',1,'legacy_files::exists','FALSE'),
    'GetPrivateProfileIntW':('kernel32.dll',4,'legacy_files::profile_int','default'),
    'UrlEscapeW':('shlwapi.dll',4,'legacy_files::url_escape','HRESULT'),
    'GetPrivateProfileStringW':('kernel32.dll',6,'k_GetPrivateProfileStringW','default or zero'),
}


def attach_legacy_files(rows):
    pending=set(LEGACY_FILES)
    for row in rows:
        api=row['api']
        if row['project']!='ReMaple' or api not in LEGACY_FILES:
            continue
        dll,n,handler,error=LEGACY_FILES[api]
        if row['dll']!=dll:
            continue
        entries=row.get('project_bindings',[])
        if api=='GetPrivateProfileStringW':
            location='kernel32_wide.cpp::'+handler
            binding=not entries and row.get('implementation')==location
        else:
            location='runtime/legacy_files.hpp::'+handler
            binding=(len(entries)==1 and entries[0].get('source')=='runtime/startup.cpp'
                     and entries[0].get('handler')==handler and entries[0].get('arguments')==str(n))
        if (api not in pending or not binding or row.get('duplicate') or row.get('status')=='conflict'
                or row.get('words')!=n or row.get('convention')!='stdcall' or row.get('argument_bits')!=[32]*n
                or row.get('isolated')!='io::'+handler or not row.get('scope') or row.get('abi_only')):
            raise ValueError('invalid legacy file binding '+api)
        pending.remove(api)
        io=api not in ('UrlEscapeW','GetTempFileNameA','GetConsoleMode','WriteConsoleA','WriteConsoleW')
        row.update(file_location=location,error=error,thread='guest',browser='filesystem' if io else 'none',
                   blocking=io and api not in ('SetEndOfFile','FlushFileBuffers','WriteFile'))
    if pending:
        raise ValueError(('missing legacy file bindings',sorted(pending)))


def attach_file_registry(rows):
    registry={'RegOpenKeyA':3,'RegOpenKeyExA':5,'RegCreateKeyExA':9,'RegQueryValueExA':6,
              'RegSetValueExA':6,'RegCloseKey':1}
    pending={(project,'advapi32.dll',api):words for project in ('ReMaple','ReBF2') for api,words in registry.items()}
    pending.update({('ReMaple','kernel32.dll','ReadFile'):5,('ReMaple','kernel32.dll','SetFilePointer'):4})
    for row in rows:
        key=row['project'],row['dll'],row['api']
        if key not in pending:continue
        words=pending.pop(key)
        if (row.get('convention')!='stdcall' or row.get('words')!=words or row.get('duplicate')
                or row.get('status')=='conflict' or not row.get('scope')):
            raise ValueError(('unexpected file or registry ABI',key))
        if key[1]=='kernel32.dll':
            handler='k_'+key[2]
            if row.get('isolated')!='io::'+handler or row.get('implementation')!='kernel32.cpp::'+handler:
                raise ValueError('unexpected kernel file binding '+handler)
            row['file_location']='runtime/file-kernel.inc::'+handler
            row['scope']+=' '+('Split offsets, unsigned low word, overflow, invalid high pointer and negative seek.'
                                if words==4 else 'Invalid count output, zero length and rejection of asynchronous reads.')
        else:
            if key[0]=='ReMaple':
                binding,=row['project_bindings']
                if (binding['source']!='runtime/registry-enumeration.hpp'
                        or binding['arguments']!=str(words) or row['isolated']!='compat::'+binding['handler']):
                    raise ValueError('unexpected registry binding '+key[2])
                row['scope']+=' Checked ANSI adapter in continue_startup with V083_CORE_REGISTRY enabled.'
            elif not (row.get('isolated') or row['scope']).startswith('system_dispatch.mjs'):
                raise ValueError('unexpected BF2 registry binding '+key[2])
            row['scope']+=' Shared HKCU sequence in registry_cases.json.'
    if pending:raise ValueError(('missing registry or file bindings',sorted(pending)))


def attach_readonly_contracts(rows):
    expected={('winmm.dll' if api.startswith('mmio') else 'kernel32.dll',api):entry
              for api,entry in READONLY_BINDINGS.items()}
    for row in rows:
        key=row['dll'],row['api']
        if row['project']!='ReMaple' or key not in expected:
            continue
        width,handler=expected.pop(key)
        bindings=row.get('project_bindings',[])
        if (len(bindings)!=1 or bindings[0].get('source')!='runtime/startup.cpp'
                or bindings[0].get('handler')!=handler or bindings[0].get('arguments')!=str(width)
                or row.get('convention')!='stdcall' or row.get('words')!=width
                or row.get('argument_bits')!=[32]*width or row.get('duplicate')
                or row.get('status')=='conflict' or row.get('opt_in') or row.get('abi_only')
                or row.get('isolated')!='io::'+handler or not row.get('scope')):
            raise ValueError('invalid read-only binding '+row['api'])
        header='readonly_mmio' if key[0]=='winmm.dll' else 'readonly_files'
        row['file_location']=f'runtime/{header}.hpp::{handler}'
    if expected:
        raise ValueError('missing read-only bindings '+str(sorted(expected)))


INTERNET_SCOPE={
    **{f'InternetOpen{suffix}':(5,'Direct synchronous session, reject asynchronous mode.') for suffix in 'AW'},
    **{f'InternetConnect{suffix}':(8,'HTTP connection descriptor without network I/O.') for suffix in 'AW'},
    **{f'HttpOpenRequest{suffix}':(8,'Default GET request and inherited parent lifetime.') for suffix in 'AW'},
    **{f'HttpSendRequest{suffix}':(5,'Missing resource then exact local GET response.') for suffix in 'AW'},
    'InternetSetStatusCallbackA':(2,'Exchange only. Zero context, no callback delivery.'),
    'InternetCloseHandle':(1,'Parent invalidation, explicit child release and repeated close.'),
    'InternetOpenUrlW':(6,'Exact in-memory HTTP URL and absent resource.'),
    'InternetReadFile':(4,'Binary short reads, EOF, invalid output and pre-send rejection.'),
    'InternetQueryDataAvailable':(4,'Remaining bytes and closed parent.'),
    'InternetSetFilePointer':(5,'Relative to end, read after seek and negative offset rejection.'),
    'HttpQueryInfoW':(5,'Status text and numeric content length, short buffer and index.'),
    'HttpAddRequestHeadersA':(4,'Bounded header append and oversize rejection. No transport.'),
    'HttpSendRequestExW':(5,'Begin POST with initial byte in INTERNET_BUFFERSW.'),
    'InternetWriteFile':(4,'Bounded POST body, reject excess and write after end.'),
    'HttpEndRequestW':(4,'Reject incomplete upload, exact POST body and local reply.'),
    'InternetGetLastResponseInfoW':(3,'Empty extended response only, size probe and UTF-16 terminator.'),
    'InternetSetCookieW':(3,'Failure only. Decline storage and reject invalid URL.'),
    'FtpGetFileA':(7,'Failure only. Read-only destination and missing name.'),
    'FtpOpenFileA':(5,'Binary read of explicit in-memory entry, missing resource.'),
    'FtpGetFileSize':(2,'High and low words, stale handle.'),
}


def attach_internet(rows,evidence):
    if not evidence.get('internet'):
        raise ValueError('missing offline internet suite')
    expected=INTERNET_SCOPE.copy()
    for row in rows:
        if row['project']!='ReMaple' or row['dll']!='wininet.dll':
            continue
        api=row['api']
        words,scope=expected.pop(api,(None,None))
        handler='offline_internet::'+api
        bindings=row.get('project_bindings',[])
        if (not words or len(bindings)!=1 or bindings[0].get('source')!='runtime/startup.cpp'
                or bindings[0].get('handler')!=handler or bindings[0].get('arguments')!=str(words)
                or row.get('status') in ('stub','conflict') or row.get('duplicate') or row.get('opt_in')
                or row.get('calls') or row.get('isolated') or row.get('abi_only') or not row.get('owners')
                or row.get('convention')!='stdcall' or row.get('words')!=words
                or row.get('argument_bits')!=[32]*words or not row.get('returns')):
            raise ValueError('invalid WinINet binding '+api)
        row.update(isolated='internet::'+api,scope='Offline ASCII only. '+scope,
                   socket_location='runtime/offline_internet.hpp::'+handler)
    if expected:
        raise ValueError('missing WinINet bindings '+str(sorted(expected)))


POLICY_SCOPE={
    'icmp.dll':{
        'IcmpCreateFile':('echo_create',0,'Two distinct guest echo handles. No socket created.'),
        'IcmpCloseHandle':('echo_close',1,'Independent lifetime, stale handle and repeated close.'),
        'IcmpSendEcho':('echo_send',8,'Guest loopback only. Overlap, empty payload, capacity, stale handle and nonlocal rejection.')},
    'iphlpapi.dll':{
        'GetBestInterface':('best_interface',2,'Guest loopback index 1, other routes unreachable, invalid output.')},
    'advapi32.dll':{
        'AllocateAndInitializeSid':('allocate_sid',11,'Guest SID authority, two subauthorities, excessive count and allocation failure.'),
        'FreeSid':('free_sid',1,'Owned guest SID and stale pointer after release.'),
        'InitializeSecurityDescriptor':('init_descriptor',2,'Absolute revision 1 descriptor, output guard and invalid revision.'),
        'SetSecurityDescriptorDacl':('set_dacl',4,'Set and clear a new guest DACL, reject invalid descriptor.'),
        'SetSecurityDescriptorSacl':('set_sacl',4,'Null, absent and explicit SACL, defaulted control, malformed ACE.'),
        'GetSecurityDescriptorSacl':('get_sacl',4,'Read present, defaulted and pointer fields. Invalid output and absent SACL.'),
        'SetEntriesInAclW':('entries',4,'New ACL only, explicit SID trustees, deny before allow and separate audit entries.'),
        'LookupPrivilegeValueA':('lookup',3,'Guest LUID only. Local name, unknown name and truncated result.'),
        'AdjustTokenPrivileges':('adjust',6,'Empty guest token, access checks, disable all, previous state size, unassigned privilege and stale handles.')},
    'kernel32.dll':{
        **{kind+'32'+step:(kind.lower()+'_entry',2,'Failure only. Denied snapshot, invalid handle and short entry. No host enumeration.')
           for kind in ('Thread','Process') for step in ('First','Next')},
        'CreateProcessW':('create_wide',10,'Failure only. No guest child. Structure checks and bounded result clearing.'),
        'WinExec':('execute',2,'Failure only. Missing command or denied launch.'),
        'EnumSystemLocalesA':('locales',2,'Two guest locales, simulated callback stop and continuation, invalid flags.'),
        'FormatMessageW':('message_w',7,'English access denied, caller and allocated buffers. Unknown message and short output.')},
}


def attach_policy(rows,evidence):
    if not evidence.get('policy') or not evidence.get('registration'):
        raise ValueError('missing guest policy evidence')
    expected={(dll,api):entry for dll,items in POLICY_SCOPE.items() for api,entry in items.items()}
    expected['kernel32.dll','FormatMessageA']=('format_message',7,'Failure only. STG_E_FILENOTFOUND without insertion arguments and unsupported request.')
    for row in rows:
        key=row['dll'],row['api']
        if row['project']!='ReMaple' or key not in expected:
            continue
        name,width,scope=expected.pop(key)
        # Both privilege operations run once per startup, including offline failure.
        expected_calls={}
        if name in ('lookup','adjust'):
            from tools.maple_calls import ROUTES
            expected_calls={'chrome-offline':1,**{scene+'-'+mode:1 for scene in ROUTES for mode in ('cold','warm')}}
        ansi=name=='format_message'
        handler=name if ansi else 'guest_policy::'+name
        source='runtime/guest-dialog.cpp' if ansi else 'runtime/startup.cpp'
        bindings=row.get('project_bindings',[])
        if (len(bindings)!=1 or bindings[0].get('source')!=source
                or bindings[0].get('handler')!=handler or bindings[0].get('arguments')!=str(width)
                or row.get('status') in ('stub','conflict') or row.get('duplicate') or row.get('opt_in')
                or row.get('calls',{})!=expected_calls or row.get('isolated') or row.get('abi_only')
                or row.get('convention')!='stdcall' or row.get('words')!=width
                or row.get('argument_bits')!=[32]*width or not row.get('returns')):
            raise ValueError('invalid policy binding '+row['api'])
        if ansi:
            row.update(isolated='registration::format_message',scope=scope)
        else:
            row['isolated']='policy::'+handler
            row.update(scope=scope,process_location='runtime/guest_policy.hpp::'+handler)
            if name=='adjust':
                row.update(error='FALSE or ERROR_NOT_ALL_ASSIGNED',blocking=False,browser='none',thread='guest')
    if expected:
        raise ValueError('missing guest policies '+str(sorted(expected)))


def attach_process_contracts(rows):
    expected={('user32.dll' if api.startswith('MessageBox') else 'kernel32.dll',api):entry
              for api,entry in PROCESS_BINDINGS.items()}
    for row in rows:
        key=row['dll'],row['api']
        if row['project']!='ReMaple' or key not in expected:
            continue
        name,width,scope=expected.pop(key)
        bindings=row.get('project_bindings',[])
        if (len(bindings)!=1 or bindings[0].get('source')!='runtime/startup.cpp'
                or bindings[0].get('handler')!=name or bindings[0].get('arguments')!=str(width)
                or row.get('status')=='conflict' or row.get('duplicate') or row.get('words')!=width
                or row.get('convention')!='stdcall' or row.get('opt_in') or row.get('abi_only')):
            raise ValueError('unexpected process binding '+row['api'])
        row.update(isolated='io::'+name,scope=scope,process_location='runtime/guest_process.hpp::'+name)
    if expected:
        raise ValueError('missing guest process contracts '+str(sorted(expected)))


RESOURCE_BINDINGS={
    'FindResourceA':('guest_find_resource_a',3,'Integer IDs, CP1252 names, #decimal IDs, missing type or name.'),
    'FindResourceW':('guest_find_resource_w',3,'UTF-16 names, #decimal IDs, invalid pointers, UK fallback.'),
    'FindResourceExW':('guest_find_resource_ex_w',4,'Type before name, exact language and absent language.'),
    'LoadResource':('guest_load_resource',2,'Image-backed payload, invalid or cross-module entry.'),
    'LockResource':('guest_lock_resource',1,'Validated guest data pointer, interior pointer and detached module.'),
    'SizeofResource':('guest_sizeof_resource',2,'Guest data length, module ownership and detached image.')}


def attach_resource_contracts(rows,exercised):
    if 'resources' not in exercised:
        raise ValueError('missing PE resource evidence')
    pending=dict(RESOURCE_BINDINGS)
    for row in rows:
        if row['project']!='ReMaple' or row['dll']!='kernel32.dll' or row['api'] not in pending:
            continue
        name,width,scope=pending.pop(row['api'])
        bindings=row.get('project_bindings',[])
        if (len(bindings)!=1 or bindings[0].get('source')!='runtime/startup.cpp'
                or bindings[0].get('handler')!=name or bindings[0].get('arguments')!=str(width)
                or row.get('status')=='conflict' or row.get('duplicate') or row.get('words')!=width
                or row.get('convention')!='stdcall' or row.get('opt_in') or row.get('abi_only')):
            raise ValueError('unexpected PE binding '+row['api'])
        row.update(isolated='resources::'+name,scope='Synthetic mapped PE32. '+scope,
                   resource_location='runtime/pe_resources.hpp::'+name)
    if pending:
        raise ValueError('missing PE resource bindings '+str(sorted(pending)))


SOCKET_ROUTES={
    'WSAGetOverlappedResult':(5,'local_net::overlapped_result'),
    'bind':(3,'local_net::bind_socket'),
    'listen':(2,'local_net::listen_socket'),
    'accept':(3,'local_net::accept_socket'),
    'sendto':(6,'local_net::send_to'),
    'recvfrom':(6,'local_net::receive_from'),
    'setsockopt':(5,'local_net::set_option'),
    'getsockopt':(5,'local_net::get_option'),
    'WSACreateEvent':(0,'local_net::create_event'),
    'WSACloseEvent':(1,'local_net::close_event'),
    'WSASetEvent':(1,'local_net::set_event'),
    'WSAResetEvent':(1,'local_net::reset_event'),
    'WSAEventSelect':(3,'local_net::event_select'),
    'WSAEnumNetworkEvents':(3,'local_net::enum_events'),
    'WSAWaitForMultipleEvents':(5,'local_net::wait_events'),
}


def attach_socket_routes(rows,mapping,exercised):
    if 'network' not in exercised:
        raise ValueError('missing network evidence')
    pending=set(SOCKET_ROUTES)
    for row in rows:
        api=row['api']
        if row['project']!='ReMaple' or row['dll']!='ws2_32.dll' or api not in SOCKET_ROUTES:
            continue
        n,handler=SOCKET_ROUTES[api]
        bindings=row.get('project_bindings',[])
        if (api not in pending or row.get('duplicate') or len(bindings)!=1
                or bindings[0].get('source')!='backends/network/winsock.cpp'
                or bindings[0].get('handler')!=handler or bindings[0].get('arguments')!=str(n)
                or row.get('convention')!='stdcall' or row.get('words')!=n
                or row.get('argument_bits')!=[32]*n or row.get('status')=='conflict'
                or mapping.get(handler,[None])[0]!='network' or not mapping[handler][1]):
            raise ValueError('unexpected guest socket route '+api)
        pending.remove(api)
        wait=api in ('WSAWaitForMultipleEvents','WSAGetOverlappedResult')
        failure={'WSAGetOverlappedResult':'FALSE','WSACreateEvent':'NULL','WSACloseEvent':'FALSE','WSASetEvent':'FALSE',
                 'WSAResetEvent':'FALSE','accept':'INVALID_SOCKET'}.get(api,'SOCKET_ERROR')
        pump=api in ('WSAEnumNetworkEvents','WSAEventSelect','WSAWaitForMultipleEvents')
        row.update(isolated='network::'+handler,scope=mapping[handler][1],
                   socket_location='runtime/guest_sockets.hpp::'+handler,thread='guest',
                   blocking=wait,browser='network' if pump else 'none',
                   error='WSA_WAIT_FAILED' if api=='WSAWaitForMultipleEvents' else failure)
    if pending:
        raise ValueError(('missing guest socket routes',sorted(pending)))


def attach_legacy_frame(row,exercised):
    if row['project']!='ReMaple' or row['api']!='__CxxFrameHandler':
        return False
    entries=row.get('project_bindings',[])
    table={'msvcr71.dll':'vc71_crt','msvcrt.dll':'legacy_crt'}.get(row['dll'])
    if (not table or len(entries)!=1 or entries[0].get('table')!=table
            or entries[0].get('alias_of')!='msvcr80.dll!__CxxFrameHandler3'
            or entries[0].get('contract',{}).get('implementation')!='msvc_eh.cpp::frame_handler3'
            or row.get('status')=='conflict' or row.get('convention')!='cdecl'
            or row.get('words')!=4 or row.get('argument_bits')!=[32]*4
            or row.get('returns')!='EXCEPTION_DISPOSITION'
            or not {'registration','ui','unwind'}.issubset(exercised)):
        raise ValueError('invalid legacy C++ frame binding '+row['dll'])
    row.update(isolated='registration + ui + unwind::frame_handler3',
               process_location='generated/msvc_eh.cpp::frame_handler3 via runtime/legacy_frame.hpp',
               scope='Generated legacy handler lookup, FuncInfo in EAX, non-C++ search, mixed SEH cleanup and typed value/reference catches. Synthetic records and guest callbacks.')
    return True


def attach_seh3(row,exercised):
    if row['project']!='ReMaple' or row['api']!='_except_handler3':
        return False
    entries=row.get('project_bindings',[])
    if (row['dll'] not in ('msvcr71.dll','msvcrt.dll') or 'seh' not in exercised
            or len(entries)!=1 or entries[0].get('handler')!='guest_filters::seh3'
            or entries[0].get('source')!='runtime/startup.cpp' or entries[0].get('arguments')!='ARGC_CDECL'
            or row.get('duplicate') or row.get('status')=='conflict'
            or row.get('convention')!='cdecl' or row.get('words')!=4 or row.get('argument_bits')!=[32]*4
            or row.get('returns') not in (None,'int','EXCEPTION_DISPOSITION')):
        raise ValueError('invalid SEH3 registration '+row['dll'])
    row.update(process_location='runtime/guest_seh3.hpp::guest_filters::seh3',
               isolated='seh::guest_filters::seh3',returns='EXCEPTION_DISPOSITION',
               error='exception disposition or fatal unwind error',thread='guest',browser='none',blocking=None,
               scope='SEH3 search, filter disposition, nested finally order and checkpoint landing. Simulated funclets. Dispatcher does not resume execution after negative filters.')
    return True


def attach_exception_filter(row,exercised):
    routes={
        ('kernel32.dll','SetUnhandledExceptionFilter'):('exchange','stdcall',1,'Exchange, replace inside a callback and reset at startup.'),
        ('kernel32.dll','UnhandledExceptionFilter'):('unhandled','stdcall',1,'Headless fallback, recursive entry, invalid disposition and callback-depth recovery.'),
        ('msvcr71.dll','__CppXcptFilter'):('cpp','cdecl',2,'Ignore non-C++ codes, forward exception pointers and continue execution on request.'),
    }
    route=routes.get((row['dll'],row['api']))
    if not route or row['project']!='ReMaple':
        return False
    name,cc,words,scope=route
    handler='guest_filters::'+name
    bindings=row.get('project_bindings',[])
    if ('seh' not in exercised or len(bindings)!=1 or bindings[0].get('source')!='runtime/startup.cpp'
            or bindings[0].get('handler')!=handler or row.get('convention')!=cc
            or bindings[0].get('arguments')!=('ARGC_CDECL' if cc=='cdecl' else str(words))
            or row.get('words')!=words or row.get('argument_bits')!=[32]*words
            or row.get('status')=='conflict'):
        raise ValueError('invalid top-level filter binding '+row['api'])
    row.update(process_location='runtime/guest_filters.hpp::'+handler,isolated='seh::'+handler,
               error='previous value' if name=='exchange' else 'exception disposition',
               thread='guest',browser='none',blocking=False if name=='exchange' else None,
               scope='Native and Wasm, simulated guest callback. '+scope)
    return True


def attach_contracts(rows,project,baseline,fixture):
    import subprocess
    from tools.maple_contracts import run,SUITES
    exercised=json.loads((baseline/'maple-contracts.json').read_text())
    for name,hashes in exercised.items():
        if name not in SUITES or run(project,name,verify=True)!=hashes:
            raise ValueError('stale contract evidence '+name)
    mapping=json.loads(subprocess.check_output([sys.executable,'-B','-c',
        'import boundaries as b,json;print(json.dumps({h:[b.contract_suite(h),s] for h,s in b.CONTRACTS.items()}))'],
        cwd=project/'tools/s8'))
    from tools.maple_bindings import isolated_handlers
    isolated_handlers(rows,project,ROOT/'vendor/recomp-kit')
    mapping['load_intro']=['intro','Guest loader order, teardown cancellation, no self-join, poll and close once with simulated waits, registers and LastError.']
    path_bindings={
        'PathCanonicalizeW':('canonical_path',2,'Bounded drive and UNC paths, dot segments and in-place output.'),
        'PathGetDriveNumberW':('drive_number',1,'ASCII drive letters and UNC rejection.'),
        'PathRemoveBackslashW':('remove_slash',1,'Trailing backslash, return address and drive root.'),
        'PathRemoveBlanksW':('remove_blanks',1,'Trim leading and trailing spaces in place.'),
        'PathStripPathW':('strip_path',1,'In-place basename with non-ASCII UTF-16.'),
        'StrToIntExW':('string_integer',3,'Signed decimal, optional hex, 32-bit wrap, invalid hex and output range.')}
    locale_bindings={
        'GetStringTypeA':('type_ansi',5,'CP1252 CT_CTYPE1, all bytes, NUL length and invalid bounds.'),
        'GetStringTypeExA':('type_ansi',5,'CP1252 CT_CTYPE1, all bytes, NUL length and invalid bounds.'),
        'FileTimeToLocalFileTime':('local_file_time',2,'UTC guest, overlapping FILETIME and invalid ranges.'),
        'GetTimeZoneInformation':('utc_zone',1,'UTC guest, 172 zero bytes, guard bytes and invalid range.'),
        'GetThreadLocale':('default_locale',0,'Pinned English UK thread default.'),
        'GetUserDefaultLCID':('default_locale',0,'Pinned English UK user default.'),
        'GetConsoleCP':('oem_page',0,'Fixed UK console input code page 850.'),
        'GetConsoleOutputCP':('oem_page',0,'Fixed UK console output code page 850.'),
        'GetOEMCP':('oem_page',0,'Pinned English UK OEM page 850.'),
        'IsValidLocale':('valid_english_locale',2,'US and UK locale profiles, installed and supported modes only.'),
        'LCMapStringA':('map_string_ansi',6,'CP1252 upper and lower, in-place, NUL count, overlap and short buffer.')}
    for suffix,flavor in [('A','ansi'),('W','wide')]:
        locale_bindings['GetLocaleInfo'+suffix]=('locale_'+flavor,4,'US and UK text and numeric fields, lengths, flags and errors.')
        locale_bindings['CompareString'+suffix]=('compare_locale_'+flavor,6,'English case and length comparisons, embedded NUL, bounds and flags. No full collation.')
    mapping['date_format_ansi']=['nls','English Gregorian dates, leap day, weekday, local defaults, ANSI picture, length and guest error paths.']
    mapping['time_format_ansi']=['nls','English time, clock failure, field suppression, AM/PM, ANSI picture, length and guest error paths.']
    mapping['throw_exception']=['throw','Entry checks, throw and rethrow dispatch selection.']
    mapping['k_RtlUnwind']=['seh','Nested raise, synthetic and caller records, unwind callback, pending target, intercept and checkpoint landing. Simulated guest handlers and scheduler.']
    for row in rows:
        if row['project']!='ReMaple' or row['status']=='conflict':
            continue
        if attach_exception_filter(row,exercised) or attach_legacy_frame(row,exercised):
            continue
        # bind_dx_shims checks the pinned non-null precedence and rejects
        # inconsistent signatures before admitting any device handler.
        device=row.get('implementation','').startswith('../dx/')
        if row.get('duplicate') and not device:
            continue
        handlers=set()
        bindings=row.get('project_bindings',[])
        if not bindings and 'implementation' in row:
            source,sep,handler=row['implementation'].partition('::')
            if sep and (ROOT/'vendor/recomp-kit/runtime'/source).read_bytes()==(
                    project/'tools/vendor/recomp-kit/runtime'/source).read_bytes():
                handlers.add(handler)
        for binding in bindings:
            if 'alias_of' in binding:
                target=binding.get('contract',{}).get('implementation','')
                handlers.add(target.partition('::')[2])
            else:
                handlers.add(binding['handler'])
        if row['dll']=='ws2_32.dll' and row['api'] in ('gethostbyname','gethostbyaddr','getservbyname','getservbyport','inet_ntoa'):
            if len(bindings)!=1 or bindings[0]['source']!='backends/network/winsock.cpp':
                raise ValueError('unexpected offline Winsock binding '+row['api'])
            row['socket_location']='runtime/offline_winsock.hpp::'+bindings[0]['handler']
        nls={'kernel32.dll':locale_bindings,'shlwapi.dll':path_bindings}.get(row['dll'],{})
        if row['api'] in nls and 'nls' in exercised:
            name,width,scope=nls[row['api']]
            if (len(bindings)!=1 or bindings[0].get('source')!='runtime/nls.cpp'
                    or handlers!={name} or bindings[0].get('arguments')!=str(width)
                    or row.get('words')!=width or row.get('convention')!='stdcall'):
                raise ValueError('unexpected NLS binding '+row['api'])
            row.update(isolated='nls::'+name,scope=scope)
            continue
        if (row['dll'],row['api'])==('msvcr71.dll','qsort'):
            if ('registration' not in exercised or len(bindings)!=1
                    or bindings[0].get('alias_of')!='msvcr80.dll!qsort'
                    or handlers!={'qsort_'} or row.get('words')!=4 or row.get('returns')!='void'
                    or row.get('convention')!='cdecl' or row.get('argument_bits')!=[32]*4):
                raise ValueError('unexpected comparator alias')
            row.update(isolated='registration::crt::qsort_',error='none',thread='guest',browser='none',
                       blocking=None,scope='VC71 alias, integer duplicates, nested sorts and invalid range rejection with simulated comparator.')
            continue
        if row.get('checked_handler'):
            handlers.discard('')
            handlers.add(row['checked_handler'])
        if len(handlers)==1:
            handler=handlers.pop()
            if (device and row['dll']=='winmm.dll' and 'waveout' in exercised and
                    handler in ('open_wave','close_wave','prepare','unprepare','write_wave','reset_wave')):
                row['isolated']='waveout::'+handler
                row['scope']='PCM8 mono headers, queue, clock completion, reset and close with a stepped host clock.'
            elif handler in mapping:
                suite,scope=mapping[handler]
                if handler=='IF_D3DTEXTURE8_AddDirtyRect':
                    suite='graphics'
                    scope='Generated D8/D9 dirty-rectangle forwarding, full texture and invalid rectangles.'
                if suite in exercised:
                    if 'opt_in' in row or 'replaced_words' in row or row.get('wasm_winmm'):
                        if 'waveout' not in exercised:
                            raise ValueError('missing WinMM registration evidence')
                        if row.get('wasm_winmm'):
                            scope='Fresh Wasm default only. Cached OFF builds retain the null shim. '+scope
                        else:
                            scope=('Opt-in only. ' if 'opt_in' in row else 'Kit registration replaced. ')+scope
                    if suite=='hot' and row['dll']=='oleaut32.dll':
                        row['automation_location']='generated/oleaut32.cpp via runtime/resources/automation.cmake'
                        failure={'o_SysFreeString':'none','o_SafeArrayCreate':'NULL','o_GetErrorInfo':'S_FALSE if empty or FAILED(hr)',
                                 'o_SetErrorInfo':'FAILED(hr)','o_CreateErrorInfo':'FAILED(hr)',
                                 'o_SysAllocString':'NULL','o_SafeArrayDestroy':'FAILED(hr)'}
                        if handler in failure:
                            row.update(error=failure[handler],blocking=False,thread='guest',browser='none')
                        if handler in ('o_SetErrorInfo','o_VariantClear','o_VariantCopy',
                                       'o_VariantCopyInd','o_VariantChangeType'):
                            # The generated implementation can invoke guest IUnknown even
                            # when the underlying kit declaration is synchronous.
                            row.update(blocking=None,automation_callback='IUnknown reference counting')
                    if suite=='seh':
                        if (row['dll']!='kernel32.dll' or row['api']!='RtlUnwind' or row.get('words')!=4
                                or row.get('convention')!='stdcall' or row.get('returns')!='void'):
                            raise ValueError('unexpected RtlUnwind binding')
                        row.update(error='invalid chain aborts',blocking=None,thread='guest',browser='none')
                    if suite=='throw' and 'unwind' in exercised:
                        if (row['dll'] not in ('msvcrt.dll','msvcr71.dll') or row['api']!='_CxxThrowException' or len(bindings)!=1
                                or bindings[0].get('alias_of')!='msvcr80.dll!_CxxThrowException'
                                or row.get('words')!=2 or row.get('convention')!='stdcall'):
                            raise ValueError('unexpected C++ exception alias')
                        scope+=' VC8 value and reference catches across C++ and two SEH cleanup frames, context, destructor and landing. Simulated callbacks.'
                        row.update(returns='void',argument_bits=[32,32],error='unhandled throw aborts',
                                   blocking=None,thread='guest',browser='none',
                                   declaration='ReMaple VC8 throw_exception alias stdcall/2')
                    kit_only=False
                    if suite=='compat' and row['dll']=='kernel32.dll':
                        adapters={'guest_debug_present':('IsDebuggerPresent',0,'none'),
                                  'guest_debug_output':('OutputDebugStringA',1,'none'),
                                  'guest_get_std':('GetStdHandle',1,'INVALID_HANDLE_VALUE'),
                                  'guest_set_std':('SetStdHandle',2,'FALSE'),
                                  'guest_load_a':('LoadLibraryExA',3,'NULL'),
                                  'guest_load_w':('LoadLibraryExW',3,'NULL')}
                        if handler in adapters:
                            api,n,error=adapters[handler]
                            if (len(bindings)!=1 or bindings[0]['source']!='runtime/startup.cpp'
                                    or bindings[0]['arguments']!=str(n) or row['api']!=api
                                    or row.get('convention')!='stdcall' or row.get('words')!=n):
                                raise ValueError('unexpected kernel adapter '+handler)
                            row.update(process_location='runtime/guest_kernel.hpp::'+handler,
                                       error=error,thread='guest',browser='none',
                                       blocking=None if handler.startswith('guest_load') else False)
                        failure={'k_IsBadCodePtr':'nonzero','k_OutputDebugStringA':'none',
                                 'k_IsDebuggerPresent':'none (fixed FALSE)','k_IsBadWritePtr':'none','k_LocalAlloc':'NULL','k_LocalFree':'input handle',
                                 'k_GetCommandLineW':'NULL','k_GetEnvironmentStrings':'NULL',
                                 'k_lstrlenA':'none','k_lstrlenW':'none',
                                 'k_GetTempPathW':'zero or required length'}
                        if handler in failure:
                            row.update(error=failure[handler],blocking=False,thread='guest',browser='none')
                    if suite=='io' and row['dll']=='kernel32.dll':
                        file_errors={'k_GetFileAttributesW':'INVALID_FILE_ATTRIBUTES','k_CreateFileW':'INVALID_HANDLE_VALUE',
                                     'k_FindFirstFileW':'INVALID_HANDLE_VALUE','k_FindNextFileW':'FALSE',
                                     'k_GetVolumeInformationW':'none (always TRUE)','k_ReadFile':'FALSE',
                                     'k_WriteFile':'FALSE','k_SetEndOfFile':'FALSE','k_FlushFileBuffers':'none (always TRUE)'}
                        if handler in file_errors:
                            row.update(error=file_errors[handler],thread='guest',browser='filesystem',
                                       blocking=True if handler=='k_ReadFile' else None)
                        if handler in ('k_VirtualQuery','k_VirtualProtect'):
                            row.update(error='zero' if handler=='k_VirtualQuery' else 'none (always TRUE)',
                                       thread='guest',browser='none',blocking=False)
                        if handler in ('k_SuspendThread','k_GetExitCodeThread'):
                            row.update(error='DWORD(-1)' if handler=='k_SuspendThread' else 'FALSE',
                                       thread='guest',browser='none',blocking=True)
                        kit_only=handler in ('k_GetExitCodeThread','k_WriteFile','k_FlushFileBuffers','k_SetEndOfFile',
                                             'k_GetVolumeInformationW','k_VirtualProtect')
                    if kit_only or 'replaced_words' in row:
                        row['abi_only']=suite+'::'+handler
                    else:
                        row['isolated']=suite+'::'+handler
                        if suite=='throw' and 'unwind' in exercised:
                            row['isolated']+=' + unwind::throw_exception'
                    row['scope']=scope

    from tools.vm_evidence import validate as validate_vm
    validate_vm(json.loads((baseline/'maple-vm.json').read_text()))
    attach_vm_contracts(rows,exercised['vm'],fixture['vm'])
    from tools.crt_aliases import attach_crt_aliases
    attach_crt_aliases(rows,project/'tools/vendor/recomp-kit/runtime',
                       ROOT/'vendor/recomp-kit/runtime',exercised)
    attach_internet(rows,exercised)
    attach_policy(rows,exercised)
    attach_process_contracts(rows)
    attach_readonly_contracts(rows)
    attach_file_registry(rows)
    attach_legacy_files(rows)
    attach_resource_contracts(rows,exercised)
    from tools.maple_bitmap import attach as attach_bitmap
    attach_bitmap(rows,exercised)
    attach_mapping_contracts(rows,exercised['io'],fixture['kernel'])
    attach_named_mappings(rows)
    attach_page_attributes(rows,exercised['vm'])
    if not {'io','registration'}<=exercised.keys():
        raise ValueError('missing clipboard evidence')
    attach_clipboard_contracts(rows)
    if 'ole' not in exercised:
        raise ValueError('missing OLE evidence')
    attach_ole_routes(rows)
    attach_socket_routes(rows,mapping,exercised)
    attach_media_entries(rows)
    if 'input' not in exercised:
        raise ValueError('missing guest input evidence')
    user_source=Path('runtime/user32.cpp')
    if (project/'tools/vendor/recomp-kit'/user_source).read_bytes()!=(ROOT/'vendor/recomp-kit'/user_source).read_bytes():
        raise ValueError('different guest User32 implementation')
    attach_input_contracts(rows)
    if not {'ui','beep'}<=exercised.keys():
        raise ValueError('missing User32 or alert mixer evidence')
    attach_window_routes(rows)
    from tools.api_matrix import winmm_default
    if winmm_default((project/'runtime/CMakeLists.txt').read_text()):
        if 'waveout' not in exercised:
            raise ValueError('missing waveout evidence')
        attach_wave_routes(rows)
    if 'environment' not in exercised or 'compat' not in exercised:
        raise ValueError('missing generated environment evidence')
    attach_environment_contracts(rows)
    if not {'wait','tls'}<=exercised.keys():
        raise ValueError('missing default kernel contracts')
    attach_wait_contracts(rows)
    attach_thread_handles(rows)
    attach_tls_contracts(rows)
    if 'heap' in exercised:
        if 'wait' not in exercised:
            raise ValueError('missing heap handle evidence')
        attach_heap_contracts(rows)


def attach_stacks(rows,probe,stacks):
    if probe['wasm']!=stacks['wasm']:
        raise ValueError('stack evidence belongs to another Wasm')
    if stacks['deferred']!=stacks['resumed']:
        raise ValueError('incomplete callback evidence')
    if 'audited' in probe:
        if (stacks.get('reference')!=STARTUP_REFERENCE
                or not re.fullmatch('[a-f0-9]{64}',stacks.get('trace',''))
                or dict(Counter(stacks['checked'])+Counter(stacks['resumed']))!=probe['audited']
                or any(probe['calls'].get(k)!=n for k,n in probe['audited'].items())):
            raise ValueError('incomplete per-call evidence')
    index={(r['dll'],r['api']):r for r in rows if r['project']=='ReBF2'}
    for field in ('checked','deferred'):
        for name,count in stacks[field].items():
            dll,api=name.split('!',1)
            key=(dll.lower(),'#'+api if api.isdecimal() else api)
            row=index[key]
            if type(count) is not int or count<=0 or field in row or (
                    count+row.get('checked',0)>row['calls'].get('node-startup',0)):
                raise ValueError('invalid stack evidence '+name)
            row[field]=count


KERNEL_SCOPE={
    'InitializeCriticalSection':'Guard bytes and initial lock count, depth and owner.',
    'EnterCriticalSection':'Recursive acquisition and blocked peer resume with preserved LastError.',
    'LeaveCriticalSection':'Partial release keeps peer blocked until final release. Peer then releases ownership.',
    'DeleteCriticalSection':'Unlocked guest record retained, guard bytes unchanged. No host allocation.',
    'FindResourceA':'Mapped icons and DLL version records, numeric and #decimal lookup, missing type and detached module.',
    'FindResourceW':'UTF-16 #decimal identifiers, unknown resource name and invalid pointer.',
    'LoadResource':'Mapped resource SHA-256 checks, misaligned entry and wrong module.',
    'LockResource':'Payload start only. Reject interior and detached pointers.',
    'SizeofResource':'Seven mapped payload lengths, invalid entries and detached modules.',
    'FreeResource':'Obsolete call returns FALSE without unloading or changing LastError. Payload remains lockable.',
    'ExitProcess':'Linked Wasm guest execution stops with full 32-bit exit code at the import boundary.',
    'GetExitCodeProcess':'Current guest process only. Pseudo handle, query access, invalid output, closed handle and denied query.',
    'CompareStringA':'English CP1252 comparison, secondary case weight, explicit and terminated lengths, invalid flags and pointers.',
    'GetLocaleInfoA':'English US default and UK fields, CP1252 pound, numeric DWORD, lengths and error paths.',
    'GetStdHandle':'Detached NULL, invalid selector, three guest console handles and reattachment.',
    'AllocConsole':'Guest byte screen and three handles, duplicate attachment rejected.',
    'FreeConsole':'Detach, stale output handle, already detached and reattach.',
    'SetConsoleMode':'Separate input and shared output flags. Invalid handle and echo without line input.',
    'SetConsoleTitleA':'Guest title only. Detached, null and ASCII title.',
    'SetConsoleScreenBufferSize':'Preserve rows, clip cursor and window, reject smaller than window.',
    'SetConsoleWindowInfo':'Absolute and relative rectangles, bad pointer and negative boundary.',
    'SetConsoleCursorPosition':'Signed coordinates, viewport shift and stale output.',
    'WriteConsoleOutputCharacterA':'Raw byte cells, row crossing, tail clipping, bad source, unchanged cursor.',
    'ReadConsoleInputA':'Key-down/up records, external wait, close by peer, thread-local error. ASCII only.',
    'IsDebuggerPresent':'Default detached guest process.',
    'LocalFree':'Null and non-owned pointer with adjacent bytes preserved.',
    'FormatMessageA':'Missing system message table, error 317, pointer and buffer clearing only.',
    'OutputDebugStringA':'Guest trace truncation at 200 ASCII characters and preserved input.',
    'SetPriorityClass':'Six guest classes, pseudo handle, set/query rights, invalid and closed handles, invalid class and restored state. No host scheduling change.',
    'SetUnhandledExceptionFilter':'Swap and restore the process-wide filter.',
    'GetTempFileNameA':'Guest-only empty file, collision, truncated prefix, explicit ID, missing directory and invalid output.',
    'GetTempFileNameW':'UTF-16 guest-only empty file, collision, truncated prefix, explicit ID, missing directory and invalid output.',
    'GetTempPathA':'Guest TMP precedence, trailing separator, size probe, short and invalid buffer.',
    'ExpandEnvironmentStringsA':'Single-pass ASCII mixed-case, unknown tokens, short and invalid output.',
    'GetComputerNameA':'Synthetic name, short buffer, invalid size pointer and success length.',
    'GetVersion':'Synthetic XP version DWORD.',
    'GetProcessTimes':'Pseudo and synthetic process handles, closed handle, insufficient query rights, output ranges and simulated elapsed time only.',
    'lstrcpyA':'Terminated byte copy and short guest range.',
    'lstrcmpiA':'ASCII case and prefix order only. No locale collation.',
    'CreateEventA':'Manual and automatic reset, named alias, initial state and blocked wake.',
    'GetProcessAffinityMask':'Pseudo process masks, invalid handle and invalid output pointer.',
    'SetProcessAffinityMask':'Single logical CPU, reject unavailable CPU bit.',
    'GetSystemInfo':'Synthetic page size and allocation granularity only.',
    'GetVersionExA':'Synthetic XP major, minor and build number only.',
    'IsProcessorFeaturePresent':'Feature 6 and unknown feature only.',
    'CloseHandle':'File double close, reject find handle, named alias refcounts, duplicate close, waiter and runnable task lifetime.',
    'CreateDirectoryW':'Unicode overlay directory and duplicate error.',
    'CreateFileW':'Unicode paths, A/W aliases, two-way share validation, invalid masks, metadata access and failed truncation without notification.',
    'CreateMutexA':'Initial owner, recursive acquisition, denied peer release and owner exit.',
    'DisableThreadLibraryCalls':'thread_notifications.mjs checks EXE, repeated DLL, null, interior, unknown and detached handles, LastError and caller thread. No static TLS or DLL thread notifications in pinned images.',
    'FindClose':'Retire enumeration, double close and failed reuse.',
    'FindFirstFileW':'Unicode wildcard, WIN32_FIND_DATAW size guard and filename.',
    'FindNextFileW':'Unicode names, short output preserves position, exhaustion and stale handle.',
    'GetCurrentDirectoryW':'Required units, truncated memory and exact UTF-16 path.',
    'GetCurrentProcess':'Current process pseudo handle only.',
    'GetCurrentProcessId':'Guest PID compared with TEB.',
    'GetCurrentThread':'Current thread pseudo handle only.',
    'GetFileSize':'Shared file length after truncation, extension, append and reopen.',
    'GetLastError':'Read seeded current TEB error.',
    'GetModuleHandleA':'Null and qualified EXE names, loaded shim and missing name.',
    'GetProcAddress':'Linked PSAPI export, missing name and missing ordinal.',
    'GetStartupInfoA':'Synthetic ANSI structure size, zero fields and trailing guard.',
    'GetSystemTimeAsFileTime':'Frozen leap day converted to 100 ns since 1601.',
    'GetThreadTimes':'Real and pseudo guest thread handles, closed and wrong-type handles, truncated output. Synthetic creation and elapsed ticks, zero exit and kernel fields.',
    'GetTickCount':'Synthetic clock origin, fractional truncation and DWORD wrap.',
    'GlobalMemoryStatus':'Synthetic total and free fields, load range and trailing guard.',
    'LoadLibraryA':'PSAPI shim lookup and missing library. No DllMain execution.',
    'LoadLibraryExA':'Zero flags, PSAPI shim and missing library. No DllMain execution.',
    'MultiByteToWideChar':'ASCII, CP1252 and UTF-8, NUL, size query, short output and invalid flags.',
    'GetOverlappedResult':'Inline disk completion, counts, EOF, invalid handles and ranges, pending poll. No queued wait provider.',
    'ReadFile':'Short reads, EOF, denied append-only handle and inline overlapped offsets with event delivery.',
    'SetFilePointer':'Absolute offsets before shrink and zero extension.',
    'SetProcessWorkingSetSize':'Fixed unsupported error. No host working set changes.',
    'WideCharToMultiByte':'ASCII, CP1252 substitution, UTF-8 surrogate pair, invalid pointers and short buffers.',
    'WriteFile':'Shared overlay write, read-only rejection, append, console output and inline overlapped writes.',
    'InterlockedIncrement':'New LONG, wraparound, adjacent words and LastError.',
    'InterlockedDecrement':'New LONG, wraparound, adjacent words and LastError.',
    'InterlockedExchange':'Old LONG, bitwise complement stored, adjacent words and LastError.',
    'InterlockedCompareExchange':'Match and mismatch, prior LONG, adjacent words and LastError.',
    'MoveFileA':'Guest overlay rename, open handle denial and existing destination.',
    'MoveFileW':'Case insensitive source, Unicode rename, sharing, collision, missing source or parent, directory, wildcard and invalid pointers.',
    'CopyFileW':'Guest copy, collision, overwrite, self-copy, missing parent and invalid pointer.',
    'DeleteFileA':'Open handle denial, moved source and closed overlay deletion.',
    'DeleteFileW':'Unicode deletion, missing file, directory and wildcard rejection.',
    'GetConsoleCP':'Detached error and attached guest code page 1252.',
    'GetConsoleOutputCP':'Detached error and attached guest code page 1252.',
    'SetConsoleCtrlHandler':'Attached handler stack, duplicate removal, ignore flag and detached error. No control signal delivery.',
    'SetThreadPriority':'Seven signed guest levels, current and suspended threads, context switches, exited and closed handles. Scheduling order unchanged.',
    'VirtualLock':'Unsupported page locking only.',
    'FindFirstChangeNotificationA':'Overlay directory and file names, recursive filtering, size change and bad path or mask.',
    'FindNextChangeNotification':'Rearm a signaled directory watch and reject a file handle.',
    'FindCloseChangeNotification':'Close four live watches, reject repeated close and unrelated file handle.',
    'FindFirstFileA':'Missing path and first item of two in-memory overlay matches.',
    'FindNextFileA':'Short buffer preserves next match, end of enumeration and closed handle.',
    'CreateFileA':'In-memory overlay, dispositions, mutual access and sharing, exclusive reopen after final close, truncation visible to observers.',
    'SetEndOfFile':'Truncate and zero extend, read-only and closed handles. No host filesystem.',
    'CreateDirectoryA':'New and case-insensitive duplicate guest directory.',
    'GetCurrentDirectoryA':'Guest directory, required size, invalid output and exact fit.',
    'GetSystemDirectoryA':'Guest path and insufficient capacity.',
    'GetFullPathNameA':'Relative path with parent traversal, size and file part pointer, invalid secondary output.',
    'CreateSemaphoreA':'Invalid counts, named object type collision and initial count.',
    'ReleaseSemaphore':'Previous count, overflow, zero increment, bad address, closed handle and reserved peer acquisition.',
    'ReleaseMutex':'Recursive release, non-owner failure, peer handoff before competing poll and abandoned ownership.',
    'SetEvent':'Manual and automatic wake before a competing poll, named aliases and invalid handle.',
    'ResetEvent':'Reset after signal preserves pending wake. Reject wrong handle type.',
    'GetSystemTime':'Fixed UTC leap day with milliseconds.',
    'FileTimeToSystemTime':'Overlapping output, fractional millisecond truncation and invalid high bit.',
    'SystemTimeToTzSpecificLocalTime':'Explicit bias crossing a month boundary and truncated zone input.',
    'FreeLibrary':'Invalid module only.',
    'Sleep':'Requested delay only. No scheduling or elapsed time.',
    'CreateThread':'Suspended thread, simulated resume, stack exhaustion and invalid output.',
    'TerminateThread':'Cooperative guest only. Suspended, blocked and current children, abandoned mutex, duplicate and invalid handles. Main entry unsupported.',
    'GetExitCodeThread':'Running, completed, invalid handle and truncated output.',
    'WaitForSingleObject':'Event reset before resume, semaphore handoff, completed thread, closed handle, mutex contention and abandonment.',
    'GetProcessHeap':'Stable process heap identity and preserved LastError.',
    'HeapAlloc':'Process heap zero fill, zero size, flag and handle rejection, oversize failure and isolation from virtual pages.',
    'HeapFree':'Ownership, interior pointer rejection, flags and double free. No private heaps.',
    'VirtualAlloc':'Reservation, serialized page attributes, mixed recommit, legacy page map and post-release rejection. No page protection faults.',
    'IsBadCodePtr':'Guest image extent, bound import slots and virtual execute flags. No per-section or instruction boundary check.',
    'IsBadReadPtr':'Checks linear bounds, zero size and page crossings, including decommitted private pages. No access faults.',
    'IsBadWritePtr':'Checks linear bounds, zero size and mixed read-only and writable private pages. No access faults.',
    'IsDBCSLeadByte':'All 256 byte values under single-byte CP1252 only.',
    'CreateFileMappingA':'Anonymous read-only file, invalid file, access, name, security and maximum.',
    'MapViewOfFile':'Guest snapshot. Aligned range, tail, independent cursor, closed file, access and length errors. No write faults.',
    'UnmapViewOfFile':'Release after mapping handle closes, reject interior or stale pointer and protect sibling view.',
    'VirtualFree':'Cross-page and whole-region decommit, release and invalid range preservation. No page protection faults.',
    'GetModuleFileNameA':'XP executable path, exact truncation, invalid module and output.',
}


CRT_SCOPE={
    'printf':'Formatted byte count on trace-only guest stdout, including UTF-8.',
    'fprintf':'Guest varargs, embedded zero, negative zero-padding, binary file and closed stream.',
    'vfprintf':'Guest va_list, 64-bit integer and invalid stream errno.',
    'swprintf':'VC71 two-word prefix, wide string, zero padding and UTF-16 terminator.',
    'free':'Release three separately allocated calendar strings.',
    '_fileno':'Stream handle as descriptor, EBADF after close.',
    '_fpclass':'Finite, subnormal, signed zero, infinities and quiet and signaling NaN.',
    '_fstat':'Live stream size and EBADF after close.',
    '_gcvt':'Negative decimal with five significant digits requested.',
    '_getcwd':'Short output ERANGE and process guest working directory.',
    '_chdir':'Relative descent and parent, rejected file target and relative stream resolution.',
    '_chmod':'Overlay read-only flag, stat mode, write and delete rejection, restore and missing file.',
    '_tempnam':'Allocated distinct candidates without file creation and invalid prefix.',
    '_isatty':'File stream and standard output only.',
    '_isnan':'Finite, signed zero, infinities, subnormal and NaN.',
    '_itoa':'Negative one in decimal and unsigned hexadecimal.',
    '_splitpath':'Drive, directory, dotted stem and extension.',
    '_stat':'Missing path ENOENT and flushed file size.',
    '_vsnwprintf':'Zero padded hexadecimal conversion including UTF-16 terminator.',
    'atan':'Four finite x87 inputs including negative zero.',
    'atof':'Negative zero, decimal exponent prefix and no conversion via x87.',
    'difftime':'Negative two-second difference via x87.',
    'fabs':'Finite nonpositive inputs and zero via x87.',
    'fclose':'Release handle and storage, reject double close.',
    'fputs':'Write ASCII to update stream and EBADF after close.',
    'rand':'First three values for seed one.',
    'srand':'Seed one followed by three checked draws.',
    'strtok':'Skip repeated delimiters, terminate token, resume and exhaust.',
    'vsprintf':'Zero padded hex, signed and unsigned I64 followed by a 32-bit word and NUL terminator.',
    'wcscmp':'Equal and ordered UTF-16 strings.',
    '___lc_collate_cp_func':'Pinned C locale collation code page before and after rejected locale change.',
    'fscanf':'Text file octal, hex, scanset, suppression, double, %n, cursor, mismatch, EOF and closed stream.',
    '_setmode':'Overlay descriptors, previous mode, CRLF conversion, invalid mode and closed descriptor.',
    'setvbuf':'Overlay output, guest and internal buffers, odd size, unbuffered, seek and exit flushing and invalid arguments.',
    '___lc_codepage_func':'Fixed default locale code page only.',
    '___lc_handle_func':'Stable aligned C locale handle array distinct from reader count.',
    '___setlc_active_func':'Fixed inactive flag, separate reader count unchanged.',
    '___unguarded_readlc_active_add_func':'Stable writable locale reader counter.',
    '__getmainargs':'Five command arguments, environment entries and null terminators.',
    '__set_app_type':'ABI only. No application type state.',
    'malloc':'Allocate guest storage and verify the live allocation before array deletion.',
    '??_V@YAXPAX@Z':'Release one live block and accept NULL.',
    '_aligned_malloc':'Alignment, base pointer, writable range, invalid alignment and overflow.',
    '_setjmp3':'Plain x86 frame without unwind parameters. Check saved nonvolatile registers and stack.',
    'longjmp':'Restore a plain x86 frame, normalize zero to one. No cross-frame SEH unwind.',
    '_initterm':'Two simulated guest returns in array order, skipping a null entry.',
    '_onexit':'Two registrations, null rejection, return pointers and reverse callback order through _cexit.',
    '_beginthread':'Scheduled guest entry frame and argument. Automatic handle closure on explicit and normal return, invalid entry and stack limit.',
    '_beginthreadex':'Suspended guest start and simulated resume. Output validation, retained handle, exit code and CloseHandle. No security attributes.',
    '_endthread':'Cooperative worker exit, automatic handle closure, thread buffer release and return to main. No main thread exit.',
    '_lock':'Recursive numbered lock, independent lock, peer blocking, resumed acquisition and exit cleanup.',
    '_unlock':'Decrement recursion, reject non-owner with EPERM and wake blocked peer after final release.',
    '_cexit':'Reverse callbacks via simulated guest returns, repeat cleanup and preserved caller frame.',
    '_c_exit':'Return with pending output and registrations intact. No separate CRT termination tables.',
    'exit':'Actual execution loop exit code. VC71 invokes a registered guest import, MSVCRT leaves VC71 registrations alone.',
    '_exit':'Immediate execution loop exit with code 97 and callbacks untouched.',
    '_assert':'Bounded assertion, filename and line trace, exit code 3, no modal UI.',
    '__security_error_handler':'Default fatal path only. Trace code and opaque guest data, exit 3 without normal callbacks.',
    '_amsg_exit':'Diagnostic number, immediate code 255, registered cleanup skipped.',
    '_purecall':'Headless R6025 path, code 255. No installed pure-call handler.',
    '?terminate@@YAXXZ':'Headless abort path with no custom termination handler. Code 3, no onexit calls.',
    'abort':'Headless immediate exit code 3, callbacks untouched. No signal handler or report UI.',
    '_wtoi':'Signed prefix and nonnumeric wide string.',
    'fopen':'Binary update, seek, interleaved buffered append at flush, read-only write rejection and invalid initial mode.',
    'fseek':'Start, relative and end seeks. Invalid origin, closed stream and negative result.',
    'ftell':'Byte position after writes, pushback and seeks. Reject closed stream and signed 32-bit overflow.',
    'localeconv':'Stable C locale decimal, empty strings and CHAR_MAX fields.',
    'strtod':'Decimal exponent, fraction, no conversion, end pointer, x87 and range error.',
    'time':'Frozen seconds with null and writable output.',
    '_ftime':'32-bit _timeb with milliseconds, PST8, padding and invalid address.',
    '_strdate':'Fixed-offset previous year, terminator and null output.',
    '_strtime':'Fixed-offset wall clock, terminator and truncated output.',
    **{op:'Guest x87 return, retained lower stack value and domain error.'
       for op in ('sin','cos','tan','acos','asin','sqrt')},
    'log':'Guest x87 result, zero range error and negative domain error.',
    'exp':'Guest x87 overflow, infinite input and errno.',
    'atoi':'Decimal leading zero, negative overflow and ERANGE.',
    'atol':'Positive decimal overflow and ERANGE.',
    '_strdup':'Independent raw byte copy and guest allocation.',
    '_strupr':'ASCII uppercase in place, high bytes preserved.',
    '_strlwr':'ASCII lowercase in place, high bytes preserved.',
    'strchr':'Byte address and NUL match.',
    'strtol':'Auto radix, sign, no conversion, bounds, errno and end pointer.',
    'strtoul':'Explicit radix, unsigned negation, overflow, errno and end pointer.',
    '_strtoi64':'EDX:EAX, signed limits, overflow, errno and end pointer.',
    '_strtoui64':'EDX:EAX, unsigned limits, overflow, errno and end pointer.',
    'strstr':'Raw byte offsets, repeated prefixes, empty, absent and non-UTF8 needles.',
    'strspn':'High-byte accepted set and empty set.',
    'strcspn':'High-byte rejected set and empty set.',
    'strrchr':'Final high byte, NUL and absent byte.',
    'strncpy':'Fixed-length non-NUL input, zero padding, truncation and adjacent guard.',
    'wcslen':'UTF-16 code units including a surrogate pair and empty string.',
    'wcstombs':'C locale high byte, count-only query, truncated and terminated output, EILSEQ.',
    'mbstowcs':'C locale byte widening, count-only query, truncation and guard.',
    '_wcsicmp':'ASCII case folding and unequal strings only.',
    'strcpy':'Raw bytes including terminator and adjacent guard.',
    'strcat':'Append raw bytes and preserve adjacent guard.',
    '__dllonexit':'Append and relocate, preserve order, reject overlapping cells, malformed lengths, stale pointers and null callback.',
    '__iob_func':'Stable guest stream table address and room for three 32-byte FILE objects.',
    '__pctype_func':'Stable character table and five C locale classifications.',
    '__p__fmode':'Guest mode word survives a second lookup.',
    '__p__commode':'Separate from the file mode word.',
    '_ismbblead':'Fixed non-lead result for four bytes in the single-byte C locale.',
    '___mb_cur_max_func':'Pinned single-byte C locale, lead byte table and rejected locale change.',
    '_CIfmod':'x87 signed remainder and zero divisor. Guest errno unchanged.',
    '_CIcosh':'x87 negative zero, range failure and retained lower stack.',
    '_CIexp':'x87 zero, range failure and retained lower stack.',
    '_CIsqrt':'x87 negative zero, positive square and domain failure.',
    '_CItanh':'x87 negative zero and signed infinities.',
    '_CIasin':'x87 negative zero and out-of-domain NaN. Guest errno unchanged.',
    '_CIsinh':'x87 negative zero and infinity.',
    'getenv':'Explicit guest environment, case-insensitive lookup, pointer shared with envp, absent and null name.',
    '_getpid':'Configured guest PID only. No host process data.',
    '__crtCompareStringA':'CP1252 English comparison, case folding, embedded NUL, negative count and unsupported code page.',
    '__crtCompareStringW':'UTF-16 English comparison, case weights, truncated counts and invalid lengths.',
    '__crtLCMapStringA':'CP1252 one-to-one upper and lower case, length probe, aliasing and short output. No sort keys or multibyte code pages.',
    '__crtLCMapStringW':'UTF-16 one-unit case mapping, in-place, no expansions or sort keys.',
    '__crtGetStringTypeW':'CT_CTYPE1 over UTF-16 including terminator, overlap and bounds. No ANSI fallback.',
    '_tzset':'Reload a fixed offset after changing the guest TZ string. No DST rule syntax.',
    'localtime':'Signed x86 time_t, fixed offset year rollover, invalid input, per-thread storage and exit cleanup.',
    'qsort':'Guest cdecl callback and return stack with simulated integer comparator. Four elements with duplicates.',
    'fflush':'In-memory overlay, all streams, one stream and invalid handle. No persistent storage.',
    'ungetc':'One replacement byte, non-consuming scan, second pushback rejected, seek discards, CRLF, closed stream and EOF.',
    'clearerr':'Clear both stream indicators after overlay failure.',
    'fwrite':'In-memory overlay, full volume and invalid source span.',
    'realloc':'Growth, release and original allocation preserved on exhaustion.',
    'calloc':'Zero initialization and multiplication exceeding guest capacity.',
    '_atoi64':'Signed decimal prefix, full EDX:EAX, limits, overflow and NULL.',
    '_wtoi64':'UTF-16 ASCII digits, decimal prefix, full EDX:EAX, limits, overflow and NULL.',
    'abs':'Signed 32-bit representable results.',
    'isgraph':'C locale graphic masks, EOF and non-ASCII byte.',
    'isprint':'C locale printable masks including blank, EOF and high byte.',
    'ispunct':'C locale ASCII punctuation mask and EOF.',
    'iscntrl':'ASCII controls including DEL and EOF.',
    'towlower':'ASCII lowercase mapping, high byte and WEOF.',
    'towupper':'ASCII uppercase mapping, high byte and WEOF.',
    'log10':'Positive power, negative input and zero with errno.',
    'sinh':'Negative zero and negative overflow with errno.',
    'cosh':'Zero and overflow with errno.',
    'tanh':'Negative zero and both infinities.',
    '_hypot':'Large value, signed zero and overflow with errno.',
    '_Gettnames':'Two independent C locale snapshots. Day, month and AM/PM strings, use with _Strftime, free.',
    '__setusermatherr':'Install and remove guest cdecl handler, simulated domain, singularity and overflow responses.',
    '_Getdays':'Independent guest allocation of English short and long weekday pairs.',
    '_Getmonths':'English month pairs, January through December.',
    'strftime':'English C locale, numeric fields, week numbers, short output and invalid input. No timezone directives.',
    '_Strftime':'Null and live English C time snapshots. Reject damaged, foreign or freed tables.',
    'perror':'Trace stderr with supplied, empty and null prefix. Preserve errno and LastError.',
    'strerror':'Guest thread buffer, English errors, unknown number and release on exit.',
    'gmtime':'Epoch in non-UTC zone, shared localtime storage and invalid input.',
    'mktime':'32-bit fixed zone, leap day normalization, rejected date preserves fields. No explicit DST override.',
    'ctime':'32-bit local calendar, thread isolation, release on exit and short input.',
    'asctime':'Shared ctime buffer, padded day, invalid month and short input.',
    '_get_osfhandle':'Guest stream descriptor identity and stale handle. No host descriptor.',
    '_lseek':'Signed SEEK_END and 32-bit overflow preservation.',
    '_lseeki64':'EDX:EAX, signed offsets across 4 GiB, invalid origin, unsafe JS integer and closed handle.',
    'fgetpos':'Unaligned 64-bit position beyond 4 GiB and short destination.',
    'fsetpos':'64-bit restore, negative position and short input.',
    'fgetwc':'Little-endian binary units and EOF only.',
    'fputwc':'Binary ASCII and non-ASCII UTF-16 units only.',
    'ungetwc':'Matching binary unit pushback clears EOF. Differing pushback unsupported.',
    '_mkdir':'Guest directory, missing parent, case-insensitive duplicate.',
    'remove':'Locked, missing and closed overlay file.',
    'rename':'Locked source and closed overlay file. Reopen and read moved data.',
    'atan2':'Both argument orders and signed zero on the negative axis.',
    'pow':'Negative integral power, square root and non-real input. Unhandled callback and EDOM.',
    'fmod':'Fraction, negative dividend, signed zero and zero divisor. No errno check.',
    'clock':'Fixed elapsed milliseconds, truncation and 32-bit rollover.',
    'rewind':'Reposition to zero and clear EOF and stream error.',
    'fgetc':'High byte, ASCII, replacement byte, EOF and closed stream.',
    'fgets':'Count limit, newline, partial final line, EOF, one-byte output, invalid range, signed count and closed stream.',
    'fputc':'Low byte retained and invalid handle rejected.',
    'putc':'Low byte retained and invalid handle rejected.',
    'floor':'Finite rounding, negative zero and nonfinite inputs via x87.',
    'ceil':'Finite rounding, negative zero and nonfinite inputs via x87.',
    'isspace':'C locale ASCII whitespace, EOF and high byte.',
    'toupper':'C locale ASCII case, EOF and high byte.',
    'iswalpha':'C locale ASCII upper/lower masks, WEOF, high word ignored.',
    'iswdigit':'C locale ASCII decimal mask, WEOF, high word ignored.',
    'iswpunct':'C locale ASCII punctuation mask, WEOF, high word ignored.',
    'iswspace':'C locale ASCII whitespace mask, WEOF, high word ignored.',
    '_ultoa':'Unsigned decimal, binary and hex, invalid radix and short guest span.',
    '_wfopen':'UTF-16 binary read and missing path in guest overlay.',
    'fread':'Short final element, EOF, zero count, invalid destination and handle.',
    'frexp':'Signed zero, normal, minimum subnormal and maximum finite.',
    'ldexp':'Exact round trips, overflow and underflow errno.',
    'modf':'Signed zero, negative integer and fraction, infinity.',
    '_controlfp':'Read, change rounding mode and restore x87 control word.',
    'signal':'Handler replacement and invalid code. No delivery.',
    'setlocale':'C locale and unsupported locale only.',
    '_snprintf':'Single hex conversion. Short, exact and terminated output.',
    '_vsnprintf':'Single hex conversion. Short, exact and terminated output.',
    'sprintf':'Single hex conversion.',
    'sscanf':'Signed decimal and hexadecimal assignments.',
}


AUDIO_SCOPE={
    'alcOpenDevice':'Single simulated device. Default name only.',
    'alcCreateContext':'Single context and invalid device. No attribute negotiation.',
    'alcMakeContextCurrent':'Selection, rejected switch, detach and restore with pending AL error.',
    'alcGetError':'ALC error and clearing independent of AL.',
    'alcGetString':'Default software device name.',
    'alGetError':'First error persists until consumed. No host exception.',
    'alDistanceModel':'Model message only. No acoustic comparison.',
    'alDopplerFactor':'Value validation and error only. No Doppler rendering.',
    'alIsExtensionPresent':'Unknown extension only.',
    'alBufferData':'PCM snapshot, truncated input and in-use rejection.',
    'alDeleteBuffers':'Referenced buffers and mixed valid/invalid lists rejected atomically.',
    'alDeleteSources':'Static buffer release, stop notification and stale source.',
    'alSourceQueueBuffers':'Atomic two-buffer enqueue and invalid name.',
    'alSourceUnqueueBuffers':'Stopped FIFO and truncated output.',
    'alSourcePlay':'Start with copied queue and parameter message. In-memory sink.',
    'alSourceRewind':'Stopped to initial with processed count reset.',
    'alSourceStop':'All queued buffers marked processed.',
    'alSourcef':'Gain and negative pitch rejection.',
    'alSourcei':'Loop and static buffer binding.',
    'alSourcefv':'Position and truncated input.',
    'alGetSourcei':'State, looping and queue counts.',
    'alListener3f':'Position snapshot.',
    'alListenerfv':'Orientation snapshot and truncated input.',
    'alGenSources':'Source creation and truncated output.',
    'alGenBuffers':'Two distinct IDs, followed by upload.',
}


USER_SCOPE={
    'MessageBoxA':'Headless default selection for seven button sets, fallback, null strings and unreadable input. No modal window.',
    'GetDesktopWindow':'Virtual desktop handle and 1024x768 bounds through GetWindowInfo.',
    'GetWindowInfo':'60-byte x86 layout, class atom, virtual desktop, focus, styles, caption and bounds. Synthetic version.',
    'SetWindowLongA':'Procedure, user data, style, extended style, invalid index and non-window rejection.',
    'DestroyWindow':'Release focused guest HWND, reject repeated close and preserve foreign handles. No destroy callback.',
    'SetFocus':'Previous focus, restoration and foreign handle rejection. No synchronous WM_SETFOCUS callback.',
    'SendInput':'Guest-only virtual and scan code keyboard events, release, translation and invalid batch rejection. No mouse or Unicode packets.',
    'PostQuitMessage':'Exit code through filtered PeekMessage, preview and removal. No graphics bindings in fixture.',
    'CreateWindowExA':'Registered class atom, client height with and without caption, title and initial focus.',
    'GetSystemMetrics':'Synthetic screen, work area, caption, monitor count and unknown index.',
    'LoadCursorA':'Synthetic nonzero cursor handle only. No resource lookup.',
    'LoadIconA':'Synthetic nonzero icon handle only. No resource lookup.',
    'RegisterClassExA':'Registered guest procedure reached via returned class atom.',
    'SetForegroundWindow':'Focus restored from a second guest window.',
    'ShowWindow':'Previous visibility returned on show and hide.',
    'SystemParametersInfoA':'Fixed unsupported result and preserved output for SPI_GETWORKAREA.',
    'UpdateWindow':'Handle presence only. No paint dispatch.',
    'DefWindowProcA':'ANSI window title copy, length, truncation and invalid output only.',
    'PeekMessageA':'Key and character filtering, peek vs removal, truncated output preserves queue.',
    'DispatchMessageA':'Simulated window proc, stdcall cleanup, return value and invalid input.',
    'TranslateMessage':'WM_KEYDOWN posts WM_CHAR. Truncated message rejected.',
    'SetWindowPos':'Position, dimensions, visibility flags and invalid handle.',
    'GetFocus':'Focus after creating the only window.',
    'GetForegroundWindow':'Foreground after creating the only window.',
    'EnumDisplaySettingsA':'Current WebGPU mode, unknown mode and invalid DEVMODEA.',
    'GetAsyncKeyState':'KeyW pressed and consumed transition bit.',
    'GetKeyState':'KeyW down and up.',
    'GetKeyboardLayout':'Fixed guest US layout used for key conversion.',
    'GetKeyboardState':'Shift and W transitions, quick Escape tap, blur reset, output guards and truncated output.',
    'MapVirtualKeyExA':'US W, Escape, Shift, extended Left and punctuation. Unknown mapping returns zero.',
    'ToAsciiEx':'US W, Escape, live Shift transitions, Ctrl, Caps Lock, punctuation, key up, unmapped key and truncated buffers.',
    'ShowCursor':'Nested visibility counts and pointer lock intent.',
    'SetCursor':'Install and clear simulated cursor.',
    'LoadImageA':'Simulated cursor resource and unsupported bitmap.',
    'LoadCursorFromFileA':'Missing file only.',
    'InflateRect':'Signed deltas and truncated rectangle.',
}


BINK_MOVIE_OPS=('CopyToBuffer@28','DoFrame@4','GetSummary@8','NextFrame@4','Pause@8','Wait@4')
# These operations have no Oman calls. Check the dispatcher separately.
BINK_ISOLATED={'binkw32.dll!_BinkOpenDirectSound@4':2,
               **{'binkw32.dll!_Bink'+op:3 for op in BINK_MOVIE_OPS}}
OPTIONAL_SCOPE={
    'bf2voipserver.dll!??0CBF2VoipServer@BF2VoipServer@@QAE@XZ':'Offline voice object initialization and adjacent guards.',
    'bf2voipserver.dll!??1CBF2VoipServer@BF2VoipServer@@QAE@XZ':'Clear the disabled voice object state word.',
    'bf2voipserver.dll!?Shutdown@CBF2VoipServer@BF2VoipServer@@QAE?AW4VRESULT@VOIP@@XZ':'Clear the disabled voice state, no server.',
    'bf2voipserver.dll!?CreateInstance@CBF2VoipServer@BF2VoipServer@@QAE?AW4VRESULT@VOIP@@IV?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@std@@AAH@Z':
        'Offline failure only. Inline and owned string cleanup, invalid output and result reference.',
    'novinthfx.dll!??0Vect3@NovintHFX@@QAE@ABN00@Z':'Overlapping double references, signed zero and invalid range.',
    'novinthfx.dll!??0mouse_settings@ApplicationData@NovintHFX@@QAE@XZ':'Constructor fields, padding and end guard only.',
    'binkw32.dll!_BinkOpen@8':'MediaUnavailable event with guest path. Null, out-of-range and unterminated path rejected. No video decoding.',
    'binkw32.dll!_BinkOpenDirectSound@4':'No sound backend. Default device and opaque interface errors via GetError. No playback.',
    **{'binkw32.dll!_Bink'+op:
       'Failed-open path only. Null and unknown handles, borrowed GetError text, unchanged output and no video events. No live movie.'
       for op in BINK_MOVIE_OPS},
    'binkw32.dll!_BinkClose@4':'Null close and rejection of unknown handles only.',
    'bf2voipserver.dll!?Initialize@CBF2VoipServer@BF2VoipServer@@QAE?AW4VRESULT@VOIP@@_N@Z':
        'Offline only. Separate constructed objects, both flags, reinit after shutdown, stale and truncated this rejected.',
    'bf2voipserver.dll!?Update@CBF2VoipServer@BF2VoipServer@@QAE?AW4VRESULT@VOIP@@XZ':
        'Offline only. Disabled state word, update after shutdown, unconstructed and destroyed objects rejected.',
    'binkw32.dll!_BinkSetSoundSystem@8':
        'Unavailable sound backend. Null and linked DirectSound callback errors via direct GetError handler, no callback or playback.',
}
OPTIONAL_MIN_CALLS={'bf2voipserver.dll!?Initialize@CBF2VoipServer@BF2VoipServer@@QAE?AW4VRESULT@VOIP@@_N@Z':3,
                    'bf2voipserver.dll!?Update@CBF2VoipServer@BF2VoipServer@@QAE?AW4VRESULT@VOIP@@XZ':3,
                    'binkw32.dll!_BinkSetSoundSystem@8':2,
                    'binkw32.dll!_BinkOpen@8':4}
OPTIONAL_ABI_ONLY={
    'novinthfx.dll!?AttachApplication@HapticsSystem@NovintHFX@@QAE_NAAUApplicationData@2@@Z',
}


SYSTEM_SCOPE={
    'crypt32.dll!CryptProtectData':'Session-only WebCrypto. Linked asynchronous return, binary and empty input, UTF-16 description, entropy, invalid ranges and unsupported flags. No Windows DPAPI compatibility.',
    'crypt32.dll!CryptUnprotectData':'Same-VM round trip, optional description and entropy, malformed input, invalid description output and LocalFree ownership. No persistent keys.',
    'avifil32.dll!AVIFileInit':'Nested initialization permits file creation until the last exit.',
    'avifil32.dll!AVIFileExit':'Balanced nested teardown and rejected reopen without initialization.',
    'avifil32.dll!AVIFileOpenA':'Create-only guest AVI, no custom handler. Duplicate open and overwrite blocked.',
    'avifil32.dll!AVIFileCreateStreamA':'One video stream with retained file, invalid type and duplicate stream.',
    'avifil32.dll!AVISaveOptions':'Single headless DIB selection, multiple streams rejected. No dialog.',
    'avifil32.dll!AVIMakeCompressedStream':'DIB pass-through retains source. External compressor rejected.',
    'avifil32.dll!AVIStreamSetFormat':'Bottom-up 24-bit BI_RGB, unsupported depth and changes after write.',
    'avifil32.dll!AVIStreamWrite':'Two padded frames with idx1 and output counts, invalid size, pointer, position and released stream.',
    'advapi32.dll!OpenProcessToken':'Single guest process, query and adjust rights only. Invalid process, access, output and close.',
    'advapi32.dll!LookupPrivilegeValueA':'Local guest LUID for SeDebugPrivilege, unknown name and invalid output.',
    'advapi32.dll!AdjustTokenPrivileges':'Empty guest token, disable all, previous state size, unassigned privilege, closed and query-only handles.',
    'shell32.dll!SHFileOperationW':'Single explicit UTF-16 file, copy, move, rename, delete, sharing, collision and invalid lists. No UI or directory operations.',
    'shell32.dll!ShellExecuteA':'Failure only. Missing target and denied external launch.',
    'shell32.dll!ShellExecuteExA':'Failure only. Structure size and denied external launch, hInstApp and hProcess outputs.',
    'kernel32.dll!CreateProcessA':'Failure only. Invalid STARTUPINFO and denied child launch, PROCESS_INFORMATION bounds.',
    'gdi32.dll!GetFontLanguageInfo':'ASCII bitmap font without shaping support, invalid DC.',
    'gdi32.dll!GetOutlineTextMetricsA':'Failure only. Bitmap font has no outlines, preserved output and invalid DC.',
    **{clipboard_key(api):'Guest clipboard only. '+fields[-1]
       for api,fields in CLIPBOARD.items() if api!='GlobalFree'},
    'shell32.dll!SHGetFolderPathW':'Synthetic personal folder, UTF-16 terminator and trailing guard.',
    'advapi32.dll!RegOpenKeyA':'Missing offline HKLM and HKCU keys, reopen an intermediate HKCU key.',
    'advapi32.dll!RegOpenKeyExA':'Offline missing key and relative read-only HKCU open.',
    'advapi32.dll!RegQueryValueExA':'HKCU DWORD, binary and default string. Size query, short buffer, invalid pointers, closed handle.',
    'advapi32.dll!RegCloseKey':'Independent HKCU handles, root, invalid handle and double close.',
    'advapi32.dll!RegCreateKeyExA':'Guest HKCU creation and reopen, disposition, invalid output, read-only HKLM.',
    'advapi32.dll!RegSetValueExA':'Guest HKCU string, DWORD and binary writes, invalid ranges and read-only handle.',
    'gdi32.dll!CreateSolidBrush':'Distinct handles preserve COLORREF, reject CloseHandle, shared DC selection and disposal.',
    'gdi32.dll!CreateCompatibleDC':'Memory DC from null or another memory DC, synthetic stock objects, reject invalid source.',
    'gdi32.dll!DeleteDC':'Wrong type, repeat deletion and release of selection without deleting caller objects.',
    'gdi32.dll!DeleteObject':'Reject selected objects and wrong types, retain stock brush, release DIB storage once.',
    'gdi32.dll!CreateDIBSection':'Anonymous RGB 24/32-bit, row padding, page alignment, signed height and invalid section or output.',
    'gdi32.dll!SelectObject':'Previous brush, font and bitmap, stale handles and exclusive bitmap selection.',
    'gdi32.dll!GetCurrentObject':'Brush, bitmap and font selections. Unknown type and stale DC.',
    'gdi32.dll!GetTextMetricsA':'Bitmap TEXTMETRICA size and metrics, selected font, invalid DC and output.',
    'gdi32.dll!GetTextMetricsW':'Bitmap TEXTMETRICW size and metrics, selected font, invalid DC and output.',
    'gdi32.dll!GetCharacterPlacementA':'ASCII identity order, advances, caret, classes, glyph indices, extent limit and invalid array.',
    'gdi32.dll!GetCharacterPlacementW':'ASCII in UTF-16, identity order, advances, caret, classes, extent limit and invalid array.',
    'gdi32.dll!GetGlyphOutlineA':'ASCII bitmap font, identity MAT2, metrics, packed and gray masks, size probe and bounds.',
    'gdi32.dll!GetGlyphOutlineW':'ASCII bitmap font, identity MAT2, metrics, packed and gray masks, size probe and bounds.',
    'gdi32.dll!ExtTextOutA':'Bottom-up 24-bit memory DC, ASCII bitmap, spacing, clipping, colors and current position.',
    'gdi32.dll!ExtTextOutW':'Top-down 32-bit memory DC, ASCII in UTF-16, spacing, clipping, colors and current position.',
    'gdi32.dll!CreateFontIndirectA':'Copy LOGFONTA including CP1252 face and reject truncated input. No rasterization.',
    'gdi32.dll!CreateFontIndirectW':'Copy LOGFONTW and reject truncated input. No rasterization.',
    'gdi32.dll!GetObjectA':'Brush, LOGFONTA fallback and BITMAP or DIBSECTION output, size probe and guards.',
    'gdi32.dll!GetObjectW':'BITMAP and LOGFONTW, including Unicode and ANSI conversion.',
    'gdi32.dll!MoveToEx':'Signed position, optional previous POINT, invalid output preserves position.',
    'gdi32.dll!SetBitmapBits':'Short, clamped and invalid writes to owned DIB memory.',
    'gdi32.dll!SetBkColor':'Per-DC COLORREF exchange, default white and invalid DC.',
    'gdi32.dll!SetTextColor':'Per-DC COLORREF exchange, default black and invalid DC.',
    'gdi32.dll!SetMapMode':'Stored mode, previous value and invalid mode. No coordinate transform.',
    'gdi32.dll!SetBkMode':'Opaque and transparent state, invalid mode and DC.',
    'gdi32.dll!SetTextAlign':'Stored flags, previous value, unsupported alignment and invalid DC.',
    'idxdiagprovider!Initialize':'Guest vtable. Short and 16-byte DxDiag parameter size.',
    'idxdiagprovider!GetRootContainer':'Guest vtable. Root container creation and traversal.',
    'idxdiagprovider!Release':'Guest vtable. Balanced AddRef and final disposal.',
    'idxdiagcontainer!GetNumberOfChildContainers':'Root, system, display list and display child counts.',
    'idxdiagcontainer!EnumChildContainerNames':'Exact UTF-16 output size, short buffer and suffix guard.',
    'idxdiagcontainer!GetChildContainer':'Resolve system, display list and display by enumerated names.',
    'idxdiagcontainer!GetProp':'Synthetic UI4 and BSTR results, adjacent sentinel and VariantClear ownership.',
    'idxdiagcontainer!Release':'Final disposal of four linked containers.',
    'd3d9.dll!Direct3DCreate9':'SDK version 31 rejected and 32 accepted. Synthetic adapter only.',
    'idirect3d9!GetAdapterIdentifier':'Invalid adapter, null output, driver and description strings with end guard.',
    'idirect3d9!GetAdapterDisplayMode':'Invalid adapter, short range, synthetic mode words and end guard.',
    'idirect3d9!CheckDeviceType':'Selected accepted and unavailable windowed color formats.',
    'ole32.dll!CoInitialize':'First and nested STA initialization on one guest thread.',
    'ole32.dll!CoUninitialize':'Balanced nested and final STA release on one guest thread.',
    'ole32.dll!CoCreateInstance':'Unknown class and DxDiag provider. Guest vtable AddRef, Initialize, GetRootContainer and Release. Only first GUID words matched.',
    'oleaut32.dll!VariantInit':'Clear exactly 16 bytes with adjacent sentinels.',
    'oleaut32.dll!VariantClear':'DirectInput release after clearing, retained BYREF, embedded NUL BSTR ownership, malformed inputs and repeated clear.',
    'winmm.dll!mixerOpen':'No driver or callback. Invalid device, callback flags and truncated handle output.',
    'winmm.dll!mixerClose':'No open mixer handle. Fixed invalid handle result.',
    'winmm.dll!mixerGetDevCapsA':'No device. Invalid output and unchanged buffer.',
    'winmm.dll!mixerGetLineInfoA':'No lines. Invalid device, handle, destination and query flags.',
    'winmm.dll!mixerGetLineControlsA':'No controls. Invalid device, handle, destination and query flags.',
    'winmm.dll!mixerGetControlDetailsA':'No control data. Invalid device, handle, destination and query flags.',
    'winmm.dll!mixerSetControlDetails':'No control changes. Invalid device, handle, source and query flags.',
    'kernel32.dll!OpenProcess':'Guest PID only. Inheritance flag, query and terminate rights. Unknown PID rejected.',
    'kernel32.dll!TerminateProcess':'Guest-only exit via Wasm execution loop, denied query-only handle and stale handle.',
    'psapi.dll!EnumProcesses':'One guest PID, short buffer and invalid byte count output.',
    'psapi.dll!EmptyWorkingSet':'Only discard disposable guest read windows. Query and quota rights, pseudo and stale handles, read position and overlay retained.',
    'dbghelp.dll!MiniDumpWriteDump':'XP guest module, system and PID metadata only. Empty writable overlay. Invalid handles, access, PID, unsupported flags and optional arguments.',
    'psapi.dll!GetProcessMemoryInfo':'Guest accounting, short and invalid buffers, closed and pseudo handles.',
    'psapi.dll!GetPerformanceInfo':'Synthetic guest page and thread fields, size and end guard only.',
    'dbghelp.dll!EnumerateLoadedModules':'One module, simulated callback stop and continue, invalid callback and closed process.',
    'ole32.dll!StringFromGUID2':'Mixed-endian GUID, UTF-16 terminator, short capacity and invalid ranges.',
    'dinput8.dll!DirectInput8Create':'ANSI root object and vtable, invalid version, IID, output and aggregation.',
    'dsound.dll!#2':'Null callback, guest stop and continue, primary and Web Audio descriptors, callback context and return stack.',
    'dsound.dll!#1':'Playback unavailable, null output handle and invalid output address.',
    'dsound.dll!#6':'Capture unavailable, null output handle and invalid output address.',
    'dsound.dll!#7':'Empty capture list only. Reject null callback.',
    'dsound.dll!#9':'Guest playback ID, explicit GUID copy, unavailable capture and invalid address.',
}


CODEC_SCOPE={
    'adler32':'Initial value and 123456789 check vector.',
    'crc32':'Initial value and comparison with Node zlib.',
    'deflateInit_':'56-byte guest stream, zlib wrapper, default method.',
    'deflateInit2_':'Raw DEFLATE with negative window bits.',
    'deflate':'Finish raw and wrapped streams, check lengths and decode with Node zlib.',
    'deflateEnd':'Release raw and wrapped streams and clear guest state.',
    'inflateInit2_':'Raw DEFLATE, null version, invalid stream size, duplicate init and reuse after errors.',
    'inflate':'Invalid block, truncation, split output, invalid guest spans and retry without state loss.',
    'inflateEnd':'Release after success and failure, reject cleared state and repeated release.',
}


WINSOCK_SCOPE={
    'connect':'Loopback UDP and TCP. Invalid sockaddr, remote address rejected, implicit local port, stream backlog and repeated connect.',
    'getpeername':'Default UDP peer address, short destination and unconnected socket.',
    'send':'Loopback datagram and stream copy, pre-accept send, missing peer, invalid buffer and shutdown.',
    'shutdown':'UDP halves, invalid mode, unconnected socket and TCP half-close with reverse delivery.',
    'listen':'Guest-only stream listener. Bound endpoint, backlog saturation, select, UDP and invalid socket rejection.',
    'accept':'Guest-only stream accept, empty queue, short output retry, peer address, queued bytes and EOF.',
    'gethostbyaddr':'Guest localhost only. Invalid address and unknown reverse lookup.',
    'getprotobyname':'Fixed offline UDP record with empty aliases and missing protocol.',
    'getservbyname':'Offline domain/udp record with network-order port and invalid input.',
    'getservbyport':'Offline http/tcp record and wrong protocol. No host services.',
    'WSAStartup':'1.1 and 2.2, invalid version, truncated WSADATA, nested startup.',
    'WSACleanup':'Nested cleanup, last reference closes remaining datagram and stream sockets, excess cleanup.',
    'WSAGetLastError':'Calling thread only, including select wakeup after close.',
    'WSASetLastError':'Independent values across two simulated guest threads.',
    'socket':'IPv4 UDP and guest-only TCP stream creation and rejection before startup.',
    'bind':'Loopback, duplicate port, repeat bind and truncated sockaddr.',
    'closesocket':'Close while select waits, repeat close and invalid handle.',
    'gethostbyname':'Offline name, hostent pointers and unknown name only. No host DNS.',
    'gethostname':'Offline guest name and truncated buffer.',
    'inet_addr':'Dotted loopback IPv4 address only.',
    'inet_ntoa':'Thread-local IPv4 text buffers.',
    'htonl':'32-bit byte order.',
    'ntohl':'32-bit byte order.',
    'htons':'16-bit byte order.',
    'ntohs':'16-bit byte order.',
    'sendto':'UDP loopback copy, truncated input and automatic port collision avoidance.',
    'recv':'Datagram following select wakeup. Stream peek, split and coalesced reads, EOF after shutdown.',
    'recvfrom':'UDP peek, truncation, invalid output, address and empty queue.',
    'select':'Read and write sets, invalid descriptor, timeout, peer delivery and close during wait.',
    'ioctlsocket':'Nonblocking flag, queued byte count and truncated word.',
    'getsockopt':'Read receive buffer size only.',
    'setsockopt':'Receive buffer option, unsupported option and invalid input.',
    'getsockname':'Implicitly allocated UDP and TCP ports.',
    '__WSAFDIsSet':'Membership of one valid socket.',
}


def attach_dispatch(index,probe,fixture,suite,scopes):
    sample=fixture[suite]
    if (sample['wasm']!=probe['wasm'] or not sample['counts']
            or sample['counts'].keys()!=sample['words'].keys()
            or not re.fullmatch('[0-9a-f]{64}',sample['trace'])):
        raise ValueError(f'invalid {suite} evidence')
    audited={(dll.lower(),'#'+api if api.isdecimal() else api) for dll,api in (k.split('!',1) for k in probe['audited'])}
    parity={dll.lower()+'!'+api:count for name,count in fixture.get('counts',{}).items()
            for dll,api in [name.split('!',1)]} if suite in ('crt','kernel') else {}
    for key,n in sample['counts'].items():
        row=index.get(key)
        words=sample['words'][key]
        linked=(key in parity and row
                and row.get('isolated')==f"import_parity.mjs ({parity[key]})")
        if (not row or not row.get('candidate') or ('isolated' in row and not linked)
                or type(n) is not int or n<=0 or type(words) is not int or words<0):
            raise ValueError(f'invalid {suite} case '+key)
        dll,api=row['dll'],row['api']
        expected=row.get('words')
        if suite=='kernel':
            minimum=13 if api in ('SetPriorityClass','SetThreadPriority') else 1
            valid=dll=='kernel32.dll' and row.get('convention')=='stdcall' and expected==words and n>=minimum
        elif suite=='optional':
            cc='stdcall' if dll=='binkw32.dll' else 'thiscall'
            valid=((key in scopes or key in OPTIONAL_ABI_ONLY) and n>=OPTIONAL_MIN_CALLS.get(key,BINK_ISOLATED.get(key,1))
                   and row.get('convention')==cc
                   and expected==words and row['candidate']=='web/boot.mjs')
        elif suite=='system':
            source='web/d3d9.mjs' if dll in ('idxdiagcontainer','idxdiagprovider','idirect3d9') else 'web/boot.mjs'
            valid=(key in scopes and row.get('convention')=='stdcall' and expected==words
                   and row['candidate']==source)
        elif suite=='codec':
            valid=(dll=='zlib122.dll' and row.get('convention')=='cdecl' and expected==words
                   and row['candidate']=='web/codec.mjs' and api in scopes)
        elif suite=='winsock':
            valid=(dll in ('ws2_32.dll','wsock32.dll') and row.get('convention')=='stdcall' and expected==words
                   and row['candidate']=='web/offline.mjs' and api in scopes)
        elif suite=='user':
            valid=(dll=='user32.dll' and row.get('convention')=='stdcall' and expected==words
                   and (api in scopes or (dll,api) in audited))
        elif suite=='audio':
            valid=(dll=='bf2openal.dll' and row.get('convention')=='cdecl' and expected==words
                   and row.get('candidate')=='web/audio.mjs' and api in scopes
                   and any(row.get('calls',{}).get('oman-'+mode) for mode in ('cold','warm')))
        else:
            cc='x87' if api.startswith('_CI') else 'cdecl'
            minimum={'_setjmp3':2,'_snprintf':3,'sprintf':2,'sscanf':2,'fscanf':2,'swprintf':2,'fprintf':2,'printf':1}.get(api)
            width_ok=expected==words if minimum is None else expected is None and words>=minimum
            valid=dll in ('msvcr71.dll','msvcrt.dll') and row.get('convention')==cc and width_ok
        scope_key=key if suite in ('system','optional') else api
        if not valid or (scope_key not in scopes and not (suite=='optional' and key in OPTIONAL_ABI_ONLY)):
            raise ValueError(f'invalid {suite} case '+key)
        if linked:
            row['isolated']+=f' + {suite}_dispatch.mjs ({n})'
            row['scope']+=' '+scopes[api]
        elif suite=='winsock' and api in ('accept','listen'):
            if n<6:
                raise ValueError('missing loopback stream tests '+key)
            row.update(isolated=f'winsock_dispatch.mjs ({n})',scope=scopes[api])
        elif suite=='system' and key=='winmm.dll!mixerClose':
            row.update(abi_only=f'system_dispatch.mjs ({n})',scope=scopes[key])
        elif suite=='kernel' and api=='IsDebuggerPresent':
            row.update(abi_only=f'kernel_dispatch.mjs ({n})',scope=scopes[api])
        elif suite=='optional' and key in OPTIONAL_ABI_ONLY:
            row.update(abi_only=f'optional_dispatch.mjs ({n})',scope='Guest stack and fixed unavailable result only.')
        elif suite in ('kernel','crt','user') and (dll,api) in audited and api in scopes:
            row.update(scope=f'{suite}_dispatch.mjs ({n}) '+scopes[api])
        elif suite=='system' and (dll,api) in audited:
            row.update(scope=f'system_dispatch.mjs ({n}) '+scopes[key])
        elif (dll,api) not in audited:
            row.update(isolated=f'{suite}_dispatch.mjs ({n})',
                       scope=scopes[scope_key])


def attach_guest_debug(rows,fixture):
    sample=fixture['guest_debug']
    if (sample['wasm']!=fixture['wasm'] or not re.fullmatch('[0-9a-f]{64}',sample['trace'])
            or (sample['queries'],sample['outputs'],sample['events'])!=(5,4,2)):
        raise ValueError('invalid guest debugger trace')
    pending={'IsDebuggerPresent':(0,'abi_only',5),'OutputDebugStringA':(1,'isolated',4)}
    for row in rows:
        api=row['api']
        if row['project']!='ReBF2' or row['dll']!='kernel32.dll' or api not in pending:continue
        width,prior,count=pending.pop(api)
        if (row.get('candidate')!='web/boot.mjs' or row.get('convention')!='stdcall'
                or row.get('words')!=width or row.get('argument_bits')!=[32]*width
                or row.get('calls') or row.get(prior)!='kernel_dispatch.mjs (1)'):
            raise ValueError('unexpected guest debugger registration '+api)
        row['isolated']=row.pop(prior)+f' + debug_dispatch.mjs ({count})'
        row['scope']='Guest observer attach, duplicate rejection, detach and reattach. ANSI message, register copy and LastError. No host debugger inspection.'
    if pending:raise ValueError('missing debug imports')


MIXER_CASES={
    'mixerOpen':(5,8,'Independent handles, invalid device, callback rejection and missing context.'),
    'mixerClose':(1,5,'Close, repeated close, context destruction and stale handle after recreation.'),
    'mixerGetDevCapsA':(3,3,'Full and short speaker caps, truncated output rejection.'),
    'mixerGetLineInfoA':(3,7,'Destination, line ID, component, target type, invalid size and stale handle.'),
    'mixerGetLineControlsA':(3,7,'Volume and mute by ID, type and enumeration. Invalid line, type, size and output.'),
    'mixerGetControlDetailsA':(3,11,'Uniform master volume and mute readback. Reset and malformed structures.'),
    'mixerSetControlDetails':(3,12,'Gain combined with OpenAL listener, mute, range and malformed structures.'),
}


def attach_playback_mixer(rows,fixture):
    sample=fixture['mixer']
    expected={'winmm.dll!'+name for name in MIXER_CASES}
    if (sample['wasm']!=fixture['wasm'] or not re.fullmatch('[0-9a-f]{64}',sample['trace'])
            or sample['words'].keys()!=expected or sample['counts'].keys()!=expected):
        raise ValueError('incomplete mixer evidence')
    pending=expected.copy()
    for row in rows:
        key=row['dll']+'!'+row['api']
        if row['project']!='ReBF2' or key not in expected:continue
        words,n,scope=MIXER_CASES[row['api']]
        prior='abi_only' if row['api']=='mixerClose' else 'isolated'
        if (key not in pending or row.get('candidate')!='web/boot.mjs' or row.get('convention')!='stdcall'
                or row.get('words')!=words or row.get('argument_bits')!=[32]*words
                or row.get('calls') or row.get('status') in ('stub','conflict')
                or row.get(prior)!=f"system_dispatch.mjs ({fixture['system']['counts'][key]})"
                or type(sample['words'][key]) is not int or sample['words'][key]!=words
                or type(sample['counts'][key]) is not int or sample['counts'][key]!=n):
            raise ValueError('unexpected mixer route '+key)
        pending.remove(key)
        previous=row.pop(prior)
        row.update(isolated=f'{previous} + mixer_dispatch.mjs ({n})',
                   scope=scope+' One active guest context and simulated Web Audio sink. No mixer callbacks.')
    if pending:raise ValueError('missing mixer inventory')


def check_optional_exports(rows,evidence):
    bink=evidence['bink']['words']
    seen=set()
    delete=False
    for row in rows:
        if row['project']!='ReBF2':
            continue
        key=row['dll'],row['api']
        if key==('msvcrt.dll',evidence['delete']):
            if (row['convention'],row['words'],row['returns'],row['argument_bits'])!=('cdecl',1,'void',[32]):
                raise ValueError('operator delete ABI mismatch')
            row['declaration']='Clang i686 MSVC operator delete cdecl/1'
            delete=True
        elif key[0]=='binkw32.dll':
            name=key[1]
            count=bink.get(name)
            if (type(count) is not int or not name.endswith('@'+str(count*4))
                    or row.get('words') not in (None,count)
                    or row.get('convention','unknown') not in ('unknown','stdcall')):
                raise ValueError('Bink export mismatch '+name)
            seen.add(name)
            # Decoration establishes stack size, not parameter types or implementation.
            row.update(convention='stdcall',words=count,declaration=f'locked Bink export stdcall/{count} slots')
    if seen!=bink.keys() or not delete:
        raise ValueError('incomplete optional export inventory')


def check_crt_locale(rows,evidence):
    sites={'__crtCompareStringA':1,'__crtCompareStringW':1,'__crtLCMapStringA':4,
           '__crtLCMapStringW':4,'__crtGetStringTypeW':2}
    if evidence.keys()!=sites.keys():
        raise ValueError('incomplete VC71 locale evidence')
    for row in rows:
        name=row['api']
        if row['project']!='ReBF2' or row['dll']!='msvcr71.dll' or name not in sites:
            continue
        n=row.get('words')
        if (type(n) is not int or evidence[name]!=[n,sites.pop(name)] or row['convention']!='cdecl'
                or row.get('argument_bits')!=[32]*n or row.get('status')=='conflict'
                or sorted(row['owners'])!=['msvcp71.dll']):
            raise ValueError('VC71 caller mismatch '+name)
        row['declaration']=f'locked MSVCP71 IAT caller cleanup cdecl/{n} slots'
    if sites:
        raise ValueError('missing VC71 locale wrappers')


def check_crt_exports(rows,evidence):
    expected={'??3@YAXPAX@Z','__p__commode','__set_app_type','__dllonexit','__getmainargs'}
    if evidence.keys()!=expected:
        raise ValueError('incomplete CRT export evidence')
    seen=set()
    for row in rows:
        api=row['api']
        if row['project']!='ReBF2' or row['dll']!='msvcr71.dll' or api not in expected:
            continue
        n=evidence[api]
        if (type(n) is not int or row.get('convention')!='cdecl' or row.get('words')!=n
                or row.get('argument_bits')!=[32]*n or row.get('status')=='conflict'):
            raise ValueError('CRT export stack mismatch '+api)
        row['declaration']=f'locked MSVCR71 export cdecl/{n} stack inputs'
        seen.add(api)
    if seen!=expected:
        raise ValueError('missing CRT inventory entry')


def attach_parity(rows,probe,fixture,checks,methods):
    if (fixture['wasm']!=probe['wasm'] or not fixture['counts']
            or not re.fullmatch('[0-9a-f]{64}',fixture['trace'])):
        raise ValueError('invalid linked parity evidence')
    index={row['dll']+'!'+row['api']:row for row in rows if row['project']=='ReBF2'}
    for key,n in fixture['counts'].items():
        dll,name=key.split('!',1)
        row=index[dll.lower()+'!'+name]
        played=any(row.get('calls',{}).get('oman-'+mode) for mode in ('cold','warm'))
        if (type(n) is not int or n<=0 or key in probe['audited'] or (key not in probe['calls'] and not played)
                or not row.get('candidate') or 'isolated' in row):
            raise ValueError('invalid parity case '+key)
        row.update(isolated=f'import_parity.mjs ({n})',
                   scope='Synthetic JS vs linked Wasm. CPU state, stack, scratch memory, file, heap and thread checks.')
    attach_dispatch(index,probe,fixture,'kernel',KERNEL_SCOPE)
    attach_dispatch(index,probe,fixture,'crt',CRT_SCOPE)
    attach_dispatch(index,probe,fixture,'audio',AUDIO_SCOPE)
    attach_dispatch(index,probe,fixture,'user',USER_SCOPE)
    attach_dispatch(index,probe,fixture,'winsock',WINSOCK_SCOPE)
    attach_dispatch(index,probe,fixture,'codec',CODEC_SCOPE)
    attach_dispatch(index,probe,fixture,'system',SYSTEM_SCOPE)
    attach_dispatch(index,probe,fixture,'optional',OPTIONAL_SCOPE)
    for (key,suite),n in sorted(checks.items()):
        if key not in methods:
            continue
        row=index[key]
        if suite not in ('d3d9','input','managed_resources') or type(n) is not int or n<=0:
            raise ValueError('invalid COM check '+key)
        evidence=f'{suite}.mjs ({n})'
        if row['api']=='PreLoad':
            if suite not in ('d3d9','managed_resources') or row['returns']!='void' or row['words']!=1:
                raise ValueError('unexpected PreLoad signature '+key)
            if suite=='d3d9':
                row.update(abi_only=evidence,scope='Resident copy and reference count only.')
            else:
                if n<5 or 'abi_only' not in row:
                    raise ValueError('incomplete managed resource fixture '+key)
                row.update(isolated=row.pop('abi_only')+' + '+evidence,
                           scope='Simulated eviction, reupload from CPU bytes, repeated hints, lock, device loss and implicit bind. No memory pressure model.')
            continue
        row['isolated']=' + '.join(filter(None,[row.get('isolated'),evidence]))
        if key=='idirectinput8a!EnumDevices':
            row['scope']='Simulated mouse and keyboard enumeration callbacks and rejection of null callback.'
        elif key=='idirectinputdevice8a!GetDeviceData':
            row['scope']='Keyboard and mouse queues, 16/20-byte records, repeated key, short tap, peek, partial read, overflow sequence, blur and reacquire.'
        elif key=='idirectinputdevice8a!Acquire':
            row['scope']='Acquire keyboard and mouse, reject cooperative level changes while acquired, reacquire after focus.'
        elif key=='idirectinputdevice8a!Unacquire':
            row['scope']='Release acquisition twice and reject subsequent state read.'
        elif key=='idirectinputdevice8a!GetCapabilities':
            row['scope']='Reject invalid sizes and address, check flags, device type and axis/button counts.'
        elif key=='idirectinputdevice8a!SetDataFormat':
            row['scope']='Keyboard 256 bytes and mouse 20 bytes. No custom format mapping.'
        elif key=='idirectinputdevice8a!SetProperty':
            row['scope']='Reject truncated property, set and query three-entry event queue.'
        elif key=='idirectinputdevice8a!SetCooperativeLevel':
            row['scope']='Before and after acquisition only. No native window ownership or exclusivity.'
        else:
            row['scope']='Guest COM receiver, vtable slot, argument count and explicit return assertions. Simulated host.'


def classify(row, audited):
    """Partial requires scoped evidence. Lookup success or a switch label is insufficient."""
    key = row['project'],row['dll'],row['api']
    checks = audited.get(key,0)
    bindings = row.get('project_bindings',[])
    if checks and (not 0 < checks <= row['calls'].get('node-startup',0) or not row.get('candidate')):
        raise ValueError(('unmatched audit',key))
    if row['status']=='conflict':
        return 'unverified','signature-conflict'
    if checks:
        return 'partial',f'compare_boot.py@{STARTUP_REFERENCE[:7]} ({checks})'
    if row['absent'] and not row['resolved'] and not row['calls']:
        return 'missing','lookup-only'
    if row.get('opt_in') and row['status']=='stub':
        return 'missing','default null-shim, '+row['opt_in']+' '+row.get('isolated','untested')
    if row['status']=='stub' and not bindings:
        return 'missing','null-shim'
    if 'abi_only' in row:
        return 'unverified','ABI only '+row['abi_only']
    if 'isolated' in row:
        return 'partial','isolated '+row['isolated']
    suites = sorted({b['isolated']['test'] for b in bindings if b.get('isolated')})
    if suites:
        return 'unverified','listed: '+'|'.join(suites)
    return 'unverified',''


# A synchronous return can depend on arbitrary guest code. Keep this distinct
# from host-side waits and from an unreviewed blocking field.
_CALLBACKS={
    'ReBF2':{
        'renddx9.dll':{'initDll':'class manager and subsystem initialization'},
        'dbghelp.dll':{'EnumerateLoadedModules':'module enumerator'},
        'dsound.dll':{'#2':'device enumerator'},
        'idirectinput8a':{'EnumDevices':'device enumerator'},
        'kernel32.dll':{**dict.fromkeys(('LoadLibraryA','LoadLibraryExA','FreeLibrary'),'DLL entry'),
                        'UnhandledExceptionFilter':'top-level filter'},
        'msvcr71.dll':{**dict.fromkeys(BF_MATH_CALLBACKS.split(),'math error handler'),
                       'qsort':'comparator','_callnewh':'new handler','exit':'onexit handlers','_cexit':'onexit handlers',
                       '_XcptFilter':'top-level filter','__CppXcptFilter':'top-level filter',
                       '_CxxThrowException':'SEH handler','_local_unwind2':'finally',
                       '_except_handler3':'filter or finally','__CxxFrameHandler':'C++ cleanup'},
        'msvcrt.dll':{'qsort':'comparator','_except_handler3':'filter or finally','__CxxFrameHandler':'C++ cleanup'},
        'user32.dll':{'DispatchMessageA':'window procedure'},
    },
    'ReMaple':{
        maple_aux.NM:maple_aux.CALLBACKS,
        maple_flash.DLL.lower():maple_flash.CALLBACKS,
        **{dll:{'DllGetClassObject':'class factory QueryInterface'} for dll in MAPLE_COM_DLLS if dll!='pcom.dll'},
        'pcom.dll':{**maple_lifecycle.CALLBACKS,'DllGetClassObject':'class factory QueryInterface','PcRootNameSpace':'root reference counting'},
        'ole32.dll':{'OleRun':'IRunnableObject'},
        'winmm.dll':{'midiOutLongMsg':'MOM_DONE'},
        'dsound.dll':{'DirectSoundEnumerateA':'output device enumerator'},
        'msacm32.dll':{'acmDriverAddA':'driver procedure','acmDriverEnum':'driver enumerator',
                       'acmFormatEnumA':'format enumerator'},
        'kernel32.dll':{'LoadLibraryA':'DLL entry','LoadLibraryW':'DLL entry','FreeLibrary':'DLL entry',
                        'LoadLibraryExA':'DLL entry','LoadLibraryExW':'DLL entry','EnumSystemLocalesA':'locale enumerator',
                        'RaiseException':'SEH handler','RtlUnwind':'SEH handler','UnhandledExceptionFilter':'top-level filter'},
        'msvcr71.dll':{'qsort':'comparator','exit':'onexit handlers','_CxxThrowException':'cleanup or catch handler',
                      '_callnewh':'new handler','__CppXcptFilter':'top-level filter','_except_handler3':'filter or finally','__CxxFrameHandler':'unwind or catch handler'},
        'msvcp71.dll':{'?_Nomemory@std@@YAXXZ':'cleanup or catch handler'},
        'msvcr80.dll':{'__CxxFrameHandler3':'unwind or catch handler'},
        'msvcrt.dll':{'_beginthreadex':'thread entry in sync mode','_CxxThrowException':'cleanup or catch handler',
                      '_except_handler3':'filter or finally','__CxxFrameHandler':'unwind or catch handler'},
        'user32.dll':{'CallNextHookEx':'keyboard hook','PeekMessageA':'timer or input pump',
                      'GetMessageA':'timer, input or host waiter','EnumThreadWindows':'window enumeration',
                      **dict.fromkeys(('CreateWindowExA','DefWindowProcA','DestroyWindow',
                                       'DispatchMessageA','SetWindowPos','UpdateWindow','SendMessageA',
                                       'MoveWindow','SendDlgItemMessageA','GetWindowTextA'),'window procedure')},
    },
}


def checked_blocking(row,*,partial=False):
    wait=row.get('blocking')
    automation=row.get('automation_callback')
    if automation and (row['project']!='ReMaple' or row['dll']!='oleaut32.dll'
                       or not row.get('automation_location') or wait is not None):
        raise ValueError('invalid generated automation callback')
    if not row.get('calls') and not partial:
        if row.get('isolated') in ('registration::crt::qsort_','seh::k_RtlUnwind',
                                   'throw::throw_exception + unwind::throw_exception','ui::frame_handler3'):
            return 'callback: '+_CALLBACKS[row['project']][row['dll']][row['api']]
        return 'callback: '+automation if automation else wait
    key=row['dll']+'!'+row['api']
    for field in ('error','thread','browser'):
        if row.get(field) in (None,'','unknown'):
            raise ValueError('missing '+field+' '+key)
    callback=automation or _CALLBACKS.get(row['project'],{}).get(row['dll'],{}).get(row['api'])
    if callback and wait is None:
        return 'callback: '+callback
    if callback or type(wait) is not bool:
        raise ValueError('ambiguous blocking behavior '+key)
    return wait


def check_called_shape(row,*,partial=False):
    if not row.get('calls') and not partial:
        return
    if row.get('convention')=='fastcall':
        from tools.bf_guest_calls import atlas_shape
        if not atlas_shape(row) or row.get('status')=='conflict':
            raise ValueError('unexpected fastcall ABI '+row['api'])
        return
    if row.get('isolated')=='haptic_devices.mjs (data)':
        from tools.haptic import valid_device_slot
        if not valid_device_slot(row) or row.get('candidate')!='web/boot.mjs::hapticData':
            raise ValueError('invalid Haptics data ABI')
        return
    if row.get('isolated')=='crt_slots.cpp (data)':
        from tools.maple_data import valid
        if not valid(row):raise ValueError('invalid Maple CRT data import')
        return
    if row.get('isolated')=='crt_data.mjs (data)':
        from tools.crt_data import valid_slot
        if not valid_slot(row):
            raise ValueError('invalid CRT data ABI '+row['api'])
        return
    if row.get('isolated')=='msvcp_exports.mjs (data)':
        from tools.bf_guest_calls import valid_cpp_object
        if not valid_cpp_object(row):
            raise ValueError('invalid MSVCP data ABI '+row['api'])
        return
    if row.get('isolated')=='python_exports.mjs (data)':
        from tools.bf_guest_calls import valid_python_object
        if not valid_python_object(row):
            raise ValueError('invalid data ABI '+row['api'])
        return
    words=row.get('words')
    convention=row.get('convention')
    widths=row.get('argument_bits',[])
    valid=(bool(row.get('declaration')) and row.get('returns') not in (None,'','unknown')
           and convention in ('cdecl','stdcall','thiscall','x87') and row.get('status')!='conflict'
           and all(type(n) is int and n>0 and n%32==0 for n in widths))
    if words is None:
        from tools.bf_guest_calls import PY_VARARGS
        python=(row.get('project')=='ReBF2' and row['dll']=='dice_py.dll' and row['api'] in PY_VARARGS)
        if python and widths!=[32]*PY_VARARGS[row['api']]:
            raise ValueError('invalid Python fixed words')
        prefix=('CPython 2.3.4' if python else 'MinGW')+f' i686 cdecl/{sum(widths)//32}+...'
        if row.get('project')=='ReBF2' and row['dll']=='msvcr71.dll' and row['api']=='swprintf':
            prefix='Wine 10 + MinGW i686 fixed prefix'
            valid=valid and widths==[32,32]
        valid=valid and convention=='cdecl' and bool(widths) and row.get('declaration')==prefix
    else:
        valid=valid and type(words) is int and sum(widths)==32*words
    if not valid:
        raise ValueError('incomplete called ABI '+row['dll']+'!'+row['api'])


def check_observed_scopes(rows,audited):
    missing=[(r['project'],r['dll'],r['api']) for r in rows if r['calls'] and not r.get('scope','').strip()]
    if missing:
        raise ValueError(('missing observed test scope',missing))
    for row in rows:
        if row['calls'] and classify(row,audited)[0]!='partial':
            raise ValueError(('missing observed behavior evidence',row['project'],row['dll'],row['api']))


def check_inventory(rows, audited):
    """Only XP probes validated separately by check_xp_tls may lack evidence."""
    gaps=[]
    for row in rows:
        status,evidence=classify(row,audited)
        if status=='partial':continue
        if (status=='missing' and evidence=='lookup-only' and row['project']=='ReMaple'
                and row['dll']=='kernel32.dll' and row['api'] in
                ('FlsAlloc','FlsFree','FlsGetValue','FlsSetValue')):continue
        gaps.append((row['project'],row['dll'],row['api'],status,evidence))
    if gaps:raise ValueError(('unexpected API coverage gaps',gaps))


def generate(rows, audited, out):
    writer=csv.writer(out,lineterminator='\n')
    writer.writerow(['project','dll','api','owners','calls','resolved','absent','coverage','evidence',
                     'location_or_candidate','convention','stack_words','argument_bits','returns',
                     'failure','blocking','thread','browser','duplicate','isolated_scope','stack_checked','callback_checked','declaration'])
    seen=set()
    counts=Counter()
    for row in rows:
        key=row['project'],row['dll'],row['api']
        if key in seen:
            raise ValueError(('duplicate inventory row',key))
        seen.add(key)
        status,evidence=classify(row,audited)
        partial=status=='partial'
        check_called_shape(row,partial=partial)
        if partial and not row.get('scope','').strip():
            raise ValueError('missing partial test scope '+row['dll']+'!'+row['api'])
        counts[key[0],status]+=1
        locations=[row[k] for k in ('mixer_location','crt_location','file_location','socket_location','resource_location','process_location','heap_location','tls_location','wait_location','automation_location','environment_location','vm_location') if k in row]
        for entry in row.get('project_bindings',[]):
            if 'alias_of' in entry:
                locations.append('alias '+entry['alias_of'])
            else:
                locations.append(entry['source']+'::'+entry['handler'])
        if row.get('guest_export'):
            locations.append(row['guest_export'])
        if row.get('implementation') or row.get('candidate'):
            entry=row.get('implementation') or row['candidate']
            if 'automation_location' not in row or not entry.startswith('oleaut32.cpp::'):
                locations.append(entry)
        if (partial or row['calls']) and not any(location and location!='unknown' and not location.endswith('::nullptr')
                                    for location in locations):
            raise ValueError('unknown called import '+row['dll']+'!'+row['api'])
        activity=['|'.join(f'{scene}={n}' for scene,n in sorted(row[field].items()))
                  for field in ('calls','resolved','absent')]
        writer.writerow([*key,'|'.join(row['owners']),*activity,status,evidence,'|'.join(locations),
                         row.get('convention'),row.get('words'),'|'.join(map(str,row.get('argument_bits',[]))),
                         row.get('returns'),row.get('error'),checked_blocking(row,partial=partial),
                         *(row.get(k) for k in ('thread','browser','duplicate')),row.get('scope'),row.get('checked'),row.get('deferred'),row.get('declaration')])
    if audited.keys()-seen:
        raise ValueError('audit outside inventory')
    return counts


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bf',type=Path)
    parser.add_argument('maple',type=Path)
    args=parser.parse_args()
    baseline=ROOT/'docs/baselines'
    bf=baseline/'bf-startup-api.json'
    audits={}
    for name,count in json.loads(bf.read_text())['audited'].items():
        dll,api=name.split('!',1)
        key='ReBF2',dll.lower(),'#'+api if api.isdecimal() else api
        if key in audits or type(count) is not int or count<=0:
            raise ValueError(name)
        audits[key]=count
    from itertools import chain
    from tools.game_calls import events as game_events, compare_rounds
    from tools.maple_calls import replay_evidence,check_xp_tls
    round_data=json.loads((baseline/'bf-oman-api.json').read_text())
    compare_rounds(round_data,json.loads((baseline/'bf-oman-replay.json').read_text()))
    if round_data['wasm']!=json.loads(bf.read_text())['wasm']:
        raise ValueError('round and startup evidence belong to different builds')
    rows=inventory({'ReBF2':bf_imports(args.bf),'ReMaple':maple_imports(args.maple)},
                   chain(events(bf,baseline/'maple-offline-api.json'),game_events(round_data),
                         replay_evidence(baseline)))
    check_xp_tls(rows,(args.maple/'build/wasm/generated/game_config.h').read_text())
    rows=list(enrich(rows,args.bf,args.maple))
    from tools.bf_com import check as check_com
    from recompcore.registry import annotate_bf_method, annotate_maple_method
    check_kernel(args.bf)
    check_audio(args.bf)
    from tools.maple_com import check as check_maple
    declarations=json.loads((baseline/'win32-x86.json').read_text())
    checks=Counter()
    methods={'ReBF2':check_com(args.bf,declarations,checks),
             'ReMaple':check_maple(ROOT/'vendor/recomp-kit',declarations,args.maple/'build/wasm/generated')}
    for row in rows:
        identity=row['dll']+'!'+row['api']
        if identity in methods[row['project']]:
            source=methods[row['project']][identity]
            if row['project']=='ReBF2':
                annotate_bf_method(row,source)
            else:
                annotate_maple_method(row,source)
    from tools.boot_evidence import parity
    fixture=json.loads((baseline/'bf-import-parity.json').read_text())
    if fixture!=parity(args.bf):
        raise ValueError('changed ReBF2 parity result')
    check_optional_exports(rows,fixture['optional_exports'])
    if not BINK_ISOLATED.keys()<=fixture['optional']['counts'].keys():
        raise ValueError('missing offline Bink cases')
    check_crt_exports(rows,fixture['crt_exports']['words'])
    check_crt_locale(rows,fixture['crt_exports']['nls'])
    subprocess.run(['node',ROOT/'tests/token_dispatch.mjs',args.bf.resolve(),fixture['wasm']],check=True)
    subprocess.run([sys.executable,'-B','tools/resource_directories.py'],cwd=args.bf,check=True,stdout=subprocess.PIPE)
    subprocess.run(['node',ROOT/'tests/thread_notifications.mjs',args.bf.resolve(),fixture['wasm']],check=True)
    subprocess.run(['node',ROOT/'tests/registry_dispatch.mjs',args.bf.resolve(),fixture['wasm']],check=True)
    attach_parity(rows,json.loads(bf.read_text()),fixture,checks,methods['ReBF2'])
    from tools.parameters_audit import verify as verify_parameters
    parameters=json.loads((baseline/'bf-parameters.json').read_text())
    verify_parameters(parameters,json.loads((baseline/'bf-stack.json').read_text()))
    desktop,=[r for r in rows if (r['project'],r['dll'],r['api'])==('ReBF2','user32.dll','SystemParametersInfoA')]
    if desktop['calls'].get('node-startup')!=len(parameters['actions']):
        raise ValueError('different desktop settings profile')
    desktop['scope']+=' Optional coreSystemParameters compared separately for nine virtual desktop calls.'
    attach_playback_mixer(rows,fixture)
    attach_guest_debug(rows,fixture)
    attach_contracts(rows,args.maple.resolve(),baseline,fixture)
    from recompcore.registry import annotate_maple_isolated
    for row in rows:
        annotate_maple_isolated(row,partial=classify(row,audits)[0]=='partial')
    attach_stacks(rows,json.loads(bf.read_text()),json.loads((baseline/'bf-stack.json').read_text()))
    from tools.msvc_signatures import annotate as annotate_msvc,annotate_returns
    msvc=json.loads((baseline/'msvc-imports.json').read_text())
    annotate_msvc(rows,msvc)
    annotate_returns(rows,msvc,fixture['cpp_returns'])
    from tools.haptic import attach as attach_haptic,attach_objects
    attach_objects(rows,fixture['haptic_objects'],fixture['wasm'])
    attach_haptic(rows,fixture['haptic'],fixture['wasm'])
    from tools.guest_exports import annotate as annotate_exports, bf_exports, maple_exports, annotate_data
    bf_tables=bf_exports((args.bf/'generated/client/src/initializers/modules.inc').read_text())
    annotate_exports(rows,{'ReBF2':bf_tables,
                           'ReMaple':maple_exports(args.maple)})
    from tools.guest_stack import annotate as annotate_guest_stack, collect
    annotate_guest_stack(rows,collect(args.bf,args.maple))
    from tools.maple_exports import run as run_exports,attach as attach_exports
    evidence=run_exports(args.maple.resolve())
    if evidence!=json.loads((baseline/'maple-exports.json').read_text()):
        raise ValueError('changed translated Maple exports')
    attach_exports(rows,evidence)
    maple_lifecycle.verify(rows,args.maple.resolve(),baseline)
    from tools import maple_miles
    miles=maple_miles.run(args.maple.resolve())
    if miles!=json.loads((baseline/'maple-miles.json').read_text()):
        raise ValueError('changed translated Miles exports')
    maple_miles.attach(rows,miles)
    aux=maple_aux.run(args.maple.resolve())
    if aux!=json.loads((baseline/'maple-aux.json').read_text()):
        raise ValueError('changed auxiliary exports')
    maple_aux.attach(rows,aux)
    maple_aux.attach_dispatch(rows,aux)
    flash=maple_flash.run(args.maple.resolve())
    if flash!=json.loads((baseline/'maple-flash.json').read_text()):
        raise ValueError('changed renderer exports')
    maple_flash.attach(rows,flash)
    from tools import maple_filters
    filters=maple_filters.run(args.maple.resolve())
    if filters!=json.loads((baseline/'maple-filters.json').read_text()):
        raise ValueError('changed filter exports')
    maple_filters.attach(rows,filters)
    annotate_data(rows,fixture['import_kinds'])
    from tools.haptic import attach_devices
    attach_devices(rows,fixture['haptic_devices'],fixture['wasm'])
    from tools.python_signatures import annotate as annotate_python
    annotate_python(rows,json.loads((baseline/'python234-x86.json').read_text()),fixture['import_kinds']['dice_py.dll'])
    from tools.bf_guest_calls import collect as guest_calls,attach as attach_guest_calls
    guest_report=guest_calls(args.bf)
    if guest_report!=json.loads((baseline/'bf-guest-calls.json').read_text()):
        raise ValueError('changed ReBF2 guest exports')
    attach_guest_calls(rows,guest_report,bf_tables,fixture)
    from tools import bf_memory_final
    final=json.loads((baseline/'bf-memory-final.json').read_text())
    if bf_memory_final.replay(args.bf,final['reference'])!=final['replay']:
        raise ValueError('changed Final Memory.dll execution')
    bf_memory_final.attach(rows,final,fixture,guest_report['memory'])
    from tools import release_exports
    release_exports.attach(rows,release_exports.collect(args.bf.resolve()))
    from tools.legacy_crt import annotate as annotate_legacy_crt
    annotate_legacy_crt(rows,json.loads((baseline/"legacy-crt.json").read_text()))
    from tools import maple_crt,maple_data
    exercised=json.loads((baseline/'maple-contracts.json').read_text())
    for row in rows:
        attach_seh3(row,exercised)
    maple_crt.attach(rows,exercised)
    maple_crt.attach_nomemory(rows,exercised)
    maple_data.attach(rows,exercised)
    from tools.bf_seh import attach as attach_bf_seh
    attach_bf_seh(rows,fixture['seh'],fixture['wasm'])
    from tools.crt_objects import attach as attach_crt_objects
    attach_crt_objects(rows,fixture['crt_objects'],fixture['wasm'])
    from tools.crt_data import attach as attach_crt_data
    attach_crt_data(rows,fixture['crt_data'])
    from tools.maple_stacks import attach as attach_maple_stacks, fingerprints, return_matrix
    offline=json.loads((baseline/'maple-stack.json').read_text())
    if offline['sources']!=fingerprints(args.maple):
        raise ValueError('changed offline stack sources')
    attach_maple_stacks(rows,offline)
    from tools.maple_stacks import attach_file_replay
    attach_file_replay(rows,json.loads((baseline/'maple-files-pair.json').read_text()))
    from io import StringIO
    ledger,summary,returns=StringIO(),StringIO(),StringIO()
    return_matrix(rows,baseline,offline,returns)
    from tools.oman_returns import return_matrix as oman_matrix,single_frame
    single_frame(rows,json.loads((baseline/'bf-oman-bink.json').read_text()),
                 json.loads((baseline/'bf-oman-single.json').read_text()),args.bf)
    oman_returns=StringIO()
    oman_matrix(rows,round_data,json.loads((baseline/'bf-oman-stack.json').read_text()),args.bf,oman_returns)
    from tools.input_evidence import route_sites,attach_sites,compare_join,check_registry_round,check_window_round
    observed=json.loads((baseline/'bf-oman-input.json').read_text())
    control=json.loads((baseline/'bf-oman-input-sync.json').read_text())
    compare_join(round_data,control,observed)
    check_registry_round(round_data,json.loads((baseline/'bf-oman-registry.json').read_text()))
    check_window_round(round_data,json.loads((baseline/'bf-oman-window.json').read_text()))
    attach_sites(rows,route_sites(observed,(args.bf/'generated/client/src/initializers/modules.inc').read_text()))
    from tools.input_evidence import join_report
    join_report(baseline)
    check_observed_scopes(rows,audits)
    check_inventory(rows,audits)
    from recompcore.registry import check_shared_abi
    print(len(check_shared_abi(rows)),'shared API signatures')
    print(generate(rows,audits,ledger))
    report(rows,summary)
    from tools.call_differences import differences
    deltas=StringIO()
    print('changed import counts',differences(rows,oman_returns,returns,deltas))
    from tools.paired_coverage import paired
    pairs=StringIO()
    media=StringIO()
    paired(ledger.getvalue(),baseline,pairs,media)
    from tools.maple_l2_evidence import matrix as l2_matrix
    l2=StringIO()
    l2_matrix(pairs.getvalue(),l2)
    for name,data in [('maple-l2',l2),('media-differences',media),('paired-coverage',pairs),('call-differences',deltas),('api-ledger',ledger),('api-coverage',summary),('maple-return-checks',returns),('bf-return-checks',oman_returns)]:
        (ROOT/'docs/plan'/f'{name}.csv').write_text(data.getvalue())
