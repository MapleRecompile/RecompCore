import unittest
from tls_trace import verify,compare_tls


class TlsTrace(unittest.TestCase):
    def setUp(self):
        ops=['Alloc','GetValue','SetValue']
        self.guest=dict(counts=['S8_API kernel32.dll!Tls'+op+' 1' for op in ops],
                        tls=['S11_TLS '+op+' 00000000'*15 for op in ops])

    def test_coverage(self):
        lines=verify(self.guest)
        for altered in (lines[:-1],lines+lines[:1],[lines[0][:-1],*lines[1:]]):
            with self.assertRaises(ValueError):
                verify(dict(self.guest,tls=altered))

    def test_state_and_order(self):
        lines=verify(self.guest)
        changed=lines.copy()
        changed[1]=changed[1][:-1]+'1'
        for altered,reason in ((changed,'last_error'),(lines[::-1],'mismatch')):
            with self.assertRaisesRegex(ValueError,reason):
                compare_tls(self.guest,dict(self.guest,tls=altered))

    def test_second_control_requires_both_getters(self):
        from tls_trace import clear_reference
        rows=['    set_eax(c, i < TLS_SLOTS ? rd32('+base+' + 4 * i) : 0);'
              for base in ('cur_tls_base()','t_me->tls')]
        legacy='\n'.join(rows)
        control=clear_reference(legacy)
        self.assertEqual(control.count('set_last_error(0);'),2)
        self.assertEqual(control.replace('    if (i < TLS_SLOTS) set_last_error(0);\n',''),legacy)
        for invalid in (rows[0],rows[1],legacy+legacy):
            with self.assertRaises(ValueError):
                clear_reference(invalid)

    def test_shadow_rejects_unseen_slots_and_failed_reads(self):
        from tls_trace import audit_shadow
        rows=self.guest['tls']
        with self.assertRaisesRegex(ValueError,'unobserved'):
            audit_shadow(dict(self.guest,tls=rows[::-1]))
        rows[1]=rows[1][:-1]+'1'
        with self.assertRaisesRegex(ValueError,'did not clear'):
            audit_shadow(self.guest)
