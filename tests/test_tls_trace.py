import unittest
from tls_trace import verify,compare_tls


class TlsTrace(unittest.TestCase):
    def setUp(self):
        ops=['Alloc','GetValue','SetValue']
        self.guest=dict(counts=['S8_API kernel32.dll!Tls'+op+' 1' for op in ops],
                        tls=['S11_TLS '+op+' 00000000'*17 for op in ops])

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

    def test_instruction_source_is_part_of_the_comparison(self):
        from tls_trace import track_inputs
        hook='void s3_instruction(X86 *c, uint32_t pc, uint32_t size, uint64_t low, uint64_t high)\n{'
        for invalid in ('',hook+hook):
            with self.assertRaises(ValueError):
                track_inputs(invalid)
        self.assertIn('s11_writer=s11_previous',track_inputs(hook+'\n}\nstatic void encode_pointer(X86 *c)\n{\n}'))
        lines=self.guest['tls'].copy()
        row=lines[1].split()
        row[-4]='00401000'
        lines[1]=' '.join(row)
        with self.assertRaisesRegex(ValueError,'ecx_writer'):
            compare_tls(self.guest,dict(self.guest,tls=lines))

    def test_process_local_input_needs_matching_origin(self):
        from contextlib import redirect_stdout
        from io import StringIO
        def guest(**edits):
            lines=self.guest['tls'].copy()
            row=lines[1].split()
            row[5]='00f38d18'
            row[-4]='00f3c0ad'
            row[-3]='00000005'
            for k,value in edits.items():
                row[int(k)]=value
            lines[1]=' '.join(row)
            return dict(self.guest,tls=lines)
        left=guest()
        with redirect_stdout(StringIO()):
            right=guest(**{'8':'00000001'})
            with self.assertRaisesRegex(ValueError,'ecx'):
                compare_tls(left,right)
            compare_tls(left,right,paired_inputs=True)
            for k in ('-4','-3','-2','-1','2','5','7','11'):
                with self.assertRaises(ValueError):
                    compare_tls(left,guest(**{'8':'00000001',k:'00000002'}),paired_inputs=True)
            for k in ('-3','-4'):
                with self.assertRaises(ValueError):
                    compare_tls(guest(**{k:'00000000'}),guest(**{k:'00000000','8':'00000001'}),
                                paired_inputs=True)

    def test_error_propagation(self):
        from tls_trace import compare_policy
        from unittest.mock import patch
        def guest(changes):
            lines=[]
            for line,edits in zip(self.guest['tls'],changes,strict=True):
                words=line.split()
                for key,value in edits.items():words[key]=f'{value:08x}'
                lines.append(' '.join(words))
            return dict(self.guest,tls=lines)
        old=guest([{}, {-2:87,-1:87}, {-2:87,-1:87,14:87}])
        fixed=guest([{}, {-2:87}, {}])
        with patch('builtins.print'):
            self.assertEqual(compare_policy(old,fixed),dict(prior=1,last=2,edi=1))
            for field in (2,5,7,8,11,14,-1,-2):
                with self.subTest(field=field),self.assertRaises(ValueError):
                    compare_policy(old,guest([{}, {-2:87}, {field:1}]))
            with self.assertRaises(ValueError):
                compare_policy(old,guest([{}, {-2:87,-1:5}, {}]))
