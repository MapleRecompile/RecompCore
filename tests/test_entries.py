import unittest
from recompcore.entries import repair_plan, verify_table
from recompcore.pe import Module

class TestEntries(unittest.TestCase):
    def test_plan(self):
        mod=Module('lib','v1',0x1000,256)
        rows=[('v1','lib',r,s) for r,s in [(4,'vtable'),(4,'trace'),(5,'operand'),(6,'data')]]
        def plan(known):
            return repair_plan(mod,rows,known,lambda pc:pc==4100,lambda pc:'a.cpp')
        self.assertEqual(plan(set())['entries'],[(4,['trace','vtable'])])
        self.assertEqual(len(plan(set())['rejected']),2)
        self.assertFalse(plan({4100})['dispatch'])
        rows.append(('v2','lib',4,'trace'))
        with self.assertRaises(ValueError): plan(set())
        with self.assertRaises(ValueError): verify_table({4},{5})

    def test_modules(self):
        from recompcore.sections import SectionIndex
        index=SectionIndex([(40,4,'dll'),(12,6,'exe')])
        self.assertEqual((index.owner(40),index.owner(17)),('dll','exe'))
        for pc in [11,18,44]:
            with self.assertRaises(ValueError): index.owner(pc)
        with self.assertRaises(ValueError): SectionIndex([(12,6,'a'),(16,4,'b')])

    def test_recovery_closure(self):
        from unittest.mock import patch
        from recompcore.entries import recover
        graph=object()
        def code(g,group,known):
            pc,=group
            return {pc},set(),['call '+str(8 if pc==4 else 4)]
        with patch('recompcore.entries.compile_missing',side_effect=code):
            result=recover({4},set(),lambda pc:graph,lambda data:{int(data.split()[1])},{4,8})
            self.assertEqual(result[0],{4,8})

    def test_reject_partial_direct_closure(self):
        from unittest.mock import patch
        from recompcore.entries import recover
        graph=object()
        def emit(g,group,known):
            return ({4},set(),['call 8']) if group=={4} else (set(),set(),[])
        with patch('recompcore.entries.compile_missing',side_effect=emit):
            with self.assertRaisesRegex(ValueError,'0x8'):
                recover({4},set(),lambda pc:graph,lambda data:{8},{4,8})
            self.assertEqual(recover({4},{8},lambda pc:graph,lambda data:{8},{4})[0],{4})
