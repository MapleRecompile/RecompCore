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
