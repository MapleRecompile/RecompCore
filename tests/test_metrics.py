import unittest
from tools.compare_runs import compare

class Compare(unittest.TestCase):
    def test_limits(self):
        def sample(t):
            return dict(scenario='indoor',environment='fixed',
                        runs=[dict(frame_ms=[t]*6000,peak_bytes=1,wasm_bytes=1,startup_ms=1)]*5)
        self.assertFalse(compare(sample(20),sample(20))['failed'])
        self.assertEqual(compare(sample(20),sample(22))['failed'],['fps','low'])
        with self.assertRaises(ValueError): compare(sample(20),sample(21)|{'scenario':'different'})
