import unittest
from wait_trace import compare_wait_calls, verify, FIELDS, HANDLERS


class WaitTrace(unittest.TestCase):
    def setUp(self):
        self.guest=dict(counts=[], waits=[])
        for op,n in HANDLERS.values():
            api=op+'W' if op.startswith('Create') else op
            dll='KERNEL32' if n==4 else 'kernel32'
            self.guest['counts'].append(f'S8_API {dll}.dll!{api} 1')
            for phase in ('in','out'):
                values=[0]*len(FIELDS)+[1]+[0]*(n-1)
                if op.startswith('Create'):
                    values.append(0)
                    if phase=='out':
                        values[FIELDS.index('eax')]=1
                        values.extend([1,1]+[0]*10)
                else:
                    values.extend([1,1]+[0]*10)
                self.guest['waits'].append(f'S11_WAIT {op} {phase}'+''.join(f' {v:08x}' for v in values))

    def test_import_totals(self):
        self.assertEqual(len(verify(self.guest)),8)
        with self.assertRaises(ValueError):
            verify(dict(self.guest,counts=self.guest['counts'][:-1]))

    def test_missing_or_incomplete(self):
        rows=self.guest['waits']
        for altered in (rows[:-1],rows+rows[:2],rows[:-1]+[rows[-1][:-9]],rows[1:]+rows[:1]):
            with self.assertRaises(ValueError):
                verify(dict(self.guest,waits=altered))

    def test_frame_and_array(self):
        for offset in [FIELDS.index('esp'),FIELDS.index('thread'),len(FIELDS)+4]:
            rows=self.guest['waits'].copy()
            parts=rows[-1].split()
            parts[3+offset]='00000002'
            rows[-1]=' '.join(parts)
            with self.assertRaises(ValueError):
                verify(dict(self.guest,waits=rows))

    def test_output_state(self):
        for offset in [FIELDS.index('eax'),FIELDS.index('error'),FIELDS.index('result'),-1]:
            rows=self.guest['waits'].copy()
            parts=rows[-1].split()
            parts[3+offset if offset>=0 else offset]='00000002'
            rows[-1]=' '.join(parts)
            with self.assertRaisesRegex(ValueError,'wait state changed'):
                compare_wait_calls(self.guest,dict(self.guest,waits=rows))

    def test_pending_requires_matching_scheduler_state(self):
        rows=self.guest['waits'][:-1]
        pending='S11_WAIT pending'+''.join(f' {v:08x}' for v in (0,0,0,1,0,1,1))
        records=verify(dict(self.guest,waits=rows+[pending]))
        self.assertEqual(records[-1][1],'pending')
        for i in range(2,9):
            fields=pending.split()
            fields[i]='00000003'
            with self.assertRaises(ValueError):
                verify(dict(self.guest,waits=rows+[' '.join(fields)]))

    def test_control_cannot_excuse_changed_return_or_unmatched_input(self):
        import contextlib
        import io
        from wait_trace import compare_wait_replay
        def changed(row,field):
            rows=self.guest['waits'].copy()
            parts=rows[row].split()
            parts[3+FIELDS.index(field)]='00000007'
            rows[row]=' '.join(parts)
            return dict(self.guest,waits=rows)
        with contextlib.redirect_stdout(io.StringIO()):
            transient=changed(0,'eax')
            with self.assertRaises(ValueError):
                compare_wait_replay(self.guest,transient,transient)
            with self.assertRaises(ValueError):
                compare_wait_replay(self.guest,transient,self.guest)
            for drift in [changed(1,'error'),changed(7,'eax'),changed(2,'eax')]:
                with self.assertRaises(ValueError):
                    compare_wait_replay(self.guest,drift,drift)

    def test_verified_tick_requires_both_call_site_and_source(self):
        import contextlib
        import io
        from wait_trace import compare_wait_replay
        def trace(pc,origin,eax):
            rows=self.guest['waits'].copy()
            for i in (0,1):
                parts=rows[i].split()
                parts[3+FIELDS.index('return')]=pc
                if i==0:
                    parts[3+FIELDS.index('tick_input')]=origin
                    parts[3+FIELDS.index('eax')]=eax
                rows[i]=' '.join(parts)
            return dict(self.guest,waits=rows)
        with contextlib.redirect_stdout(io.StringIO()):
            for pc,origin in [('104afa7b','00000001'),('104afa7c','00000001'),('104afa7b','00000000')]:
                a=trace(pc,origin,'00000010')
                b=trace(pc,origin,'00000011')
                if pc=='104afa7b' and origin=='00000001':
                    compare_wait_replay(a,b,a)
                else:
                    with self.assertRaises(ValueError):
                        compare_wait_replay(a,b,b)

    def test_peer_handoff(self):
        import contextlib
        import io
        from wait_trace import verify_peer
        def handoff(child=2,main=1,exit_status=128):
            waits=self.guest['waits'][:4]
            counts=self.guest['counts'][:2]+['S8_API kernel32.dll!WaitForSingleObject 4',
                                             'S8_API kernel32.dll!WaitForMultipleObjects 1']
            for index,tid in enumerate([child,child,main,child,main]):
                for line in self.guest['waits'][6:8] if index==4 else self.guest['waits'][4:6]:
                    fields=line.split()
                    fields[3+FIELDS.index('thread')]=f'{tid:08x}'
                    if index==4 and fields[2]=='out':
                        fields[3+FIELDS.index('eax')]=f'{exit_status:08x}'
                    waits.append(' '.join(fields))
            return dict(counts=counts,waits=waits)
        with contextlib.redirect_stdout(io.StringIO()):
            verify_peer(handoff())
            for invalid in (handoff(child=1),handoff(exit_status=0),self.guest):
                with self.assertRaises(ValueError):
                    verify_peer(invalid)
