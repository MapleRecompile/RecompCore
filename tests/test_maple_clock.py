import json
import subprocess
import unittest

from maple_browser import clock_probe


class WorkerClock(unittest.TestCase):
    def probe(self, trace, middle=""):
        glue,worker=clock_probe("""
var _emscripten_date_now = () => Date.now();
var _emscripten_get_now = () => performance.timeOrigin + performance.now();
""", """const exit=module.callMain()
postMessage({exit,milestones:[]})""",trace)
        source=glue+"""
module.callMain=()=>[_emscripten_date_now(),"""+middle+"""_emscripten_get_now()]
function postMessage(value){console.log(JSON.stringify(value))}
"""+worker
        return subprocess.run(['node','-e',source],capture_output=True,text=True,timeout=10)

    def test_clock_inputs(self):
        live=json.loads(self.probe(None).stdout)
        self.assertEqual([kind for kind,_ in live['clock']],['date_now','get_now'])
        self.assertEqual(json.loads(self.probe(live['clock']).stdout),live)
        fixed=[['date_now',123],['get_now',456.25]]
        self.assertEqual(json.loads(self.probe(fixed).stdout)['exit'],[123,456.25])
        for invalid in ([],fixed[:1],fixed[::-1]):
            result=self.probe(invalid)
            self.assertNotEqual(result.returncode,0)
            self.assertIn('clock divergence',result.stderr)

    def test_live_peer_interval(self):
        middle='s11Peer(true),_emscripten_date_now(),s11Peer(false),'
        fixed=[['date_now',123],['peer_begin',0],['peer_end',0],['get_now',456]]
        replay=json.loads(self.probe(fixed,middle).stdout)
        self.assertEqual(replay['clock'],fixed)
        self.assertEqual(replay['exit'][::4],[123,456])
        self.assertGreater(replay['exit'][2],456)
        self.assertNotEqual(self.probe(fixed,middle+'s11Peer(false),').returncode,0)
        self.assertNotEqual(self.probe(fixed,middle+'_emscripten_date_now(),').returncode,0)


class ReplayWorker(unittest.TestCase):
    def replay(self,errors,*,stack=True,retry_clock=False):
        from pathlib import Path
        from unittest.mock import patch
        from maple_browser import replay_worker
        trace=[['date_now',42],['get_now',43]]
        with patch('maple_browser.launch',side_effect=errors) as launch, patch('builtins.print'):
            try:
                return replay_worker('project',Path('new'),'build',trace,stack=stack,retry_clock=retry_clock)
            finally:
                self.calls=launch.call_count
                self.assertEqual(len({c.args[1] for c in launch.call_args_list}),self.calls)
                for call in launch.call_args_list:
                    self.assertEqual(call.kwargs['trace'],[['date_now',42],['get_now',43]])

    def test_full_retry(self):
        mismatch=RuntimeError('clock divergence 1 expected get_now got date_now Error')
        self.assertEqual(self.replay([mismatch,'verified']),'verified')
        self.assertEqual(self.calls,2)
        with self.assertRaises(RuntimeError):
            self.replay([mismatch]*3)
        self.assertEqual(self.calls,3)
        with self.assertRaises(RuntimeError):
            self.replay([mismatch],stack=False)
        self.assertEqual(self.calls,1)

    def test_policy_retry(self):
        mismatch=RuntimeError('Error: clock divergence 73 expected get_now got date_now Error')
        self.assertEqual(self.replay([mismatch,'verified'],stack=False,retry_clock=True),'verified')
        self.assertEqual(self.calls,2)
        with self.assertRaises(RuntimeError):
            self.replay([RuntimeError('Error: stack mismatch')],stack=False,retry_clock=True)
        self.assertEqual(self.calls,1)

    def test_other_errors_propagate(self):
        for failure in (ValueError('incomplete clock replay'),RuntimeError('unavailable import'),
                        RuntimeError('clock divergence 100 expected undefined got get_now')):
            with self.assertRaises(type(failure)):
                self.replay([failure])
            self.assertEqual(self.calls,1)
