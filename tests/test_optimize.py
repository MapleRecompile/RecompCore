import unittest
from collections import Counter
from recompcore.optimize import clusters, direct_calls, select

class TestOptimizer(unittest.TestCase):
    def test_limits(self):
        self.assertEqual(clusters(Counter({(1,2):4,(2,3):2}),width=2),[[[1,2],[2]]])
        with self.assertRaises(ValueError): direct_calls('recomp_call(c,unknown);')
        with self.assertRaises(ValueError): select([],[],())
