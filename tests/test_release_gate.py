import csv
import json
from io import StringIO
import subprocess
import sys
import unittest

from tools.release_gate import DOCS,INPUTS,backlog,inventory,report,check_failure_evidence


class ReleaseGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files={key:(DOCS/'plan'/(key+'.csv')).read_text() for key in INPUTS}
        cls.rows=list(csv.DictReader(StringIO(cls.files['api-ledger'])))

    def test_reproducible(self):
        self.assertEqual(report(self.files),(DOCS/'plan/release-coverage.csv').read_text())
        self.assertEqual(backlog(self.files['api-ledger']),(DOCS/'plan/release-open.csv').read_text())

    def test_release_exit_status(self):
        gate=DOCS.parent/'tools/release_gate.py'
        proc=subprocess.run([sys.executable,'-B',gate],capture_output=True,text=True)
        pending=list(csv.DictReader(StringIO(backlog(self.files['api-ledger']))))
        self.assertEqual(proc.returncode,int(bool(pending)),proc.stderr)
        self.assertEqual(proc.stderr.strip(),'L2 incomplete' if pending else '')

    def test_target_substitution(self):
        changed=self.files.copy()
        changed['api-ledger']=changed['api-ledger'].replace('getSoundEngine','anotherGetter',1)
        with self.assertRaisesRegex(ValueError,'changed L1 targets'):
            report(changed)

    def test_reject_unbound_or_malformed(self):
        i=next(i for i,r in enumerate(self.rows) if '::nullptr' in r['location_or_candidate'])
        for change in [dict(location_or_candidate='shim::nullptr|override'),dict(returns=''),
                       dict(thread=''),dict(owners='',calls='',resolved=''),dict(calls='cold=0'),
                       dict(resolved='x=1|x=2'),dict(isolated_scope=''),dict(blocking='unknown')]:
            with self.subTest(change=change),self.assertRaises(ValueError):
                inventory(self.rows[:i]+[dict(self.rows[i],**change)]+self.rows[i+1:])

    def test_optional_and_data(self):
        for name,change in [('FlsAlloc',dict(resolved='audio-cold=3')),
                            ('FlsFree',dict(absent='audio-cold=1')),
                            ('PyCObject_Type',dict(convention='cdecl'))]:
            with self.subTest(name=name),self.assertRaises(ValueError):
                inventory([dict(r,**change) if r['api']==name else r for r in self.rows])

    def test_evidence_drift(self):
        for key in ['paired-coverage','maple-l2','call-differences','api-coverage',
                    'maple-return-checks','bf-return-checks']:
            changed=self.files.copy()
            changed[key]='\n'.join(changed[key].splitlines()[:-1])+'\n'
            with self.subTest(key=key),self.assertRaises(ValueError):
                report(changed)

    def test_missing_failure_evidence(self):
        base=DOCS/'baselines'
        for name in ('allocator_paths','vc7_boundaries','crt_refusal','task'):
            linked=json.loads((base/'bf-release-exports.json').read_text())
            task=json.loads((base/'maple-taskmem.json').read_text())
            if name=='task':
                task['results']['ZtlTaskMemReallocImp']['access_violations']=0
            elif name=='vc7_boundaries':
                linked[name]['checks'].popitem()
            elif name=='crt_refusal':
                linked[name]['entries']['malloc']['calls']=1
            else:
                next(iter(linked[name]['entries'].values()))['rejected']=0
            with self.subTest(name=name),self.assertRaises(ValueError):
                check_failure_evidence(self.rows,linked,task)

    def test_abi_mismatch(self):
        changed=self.files.copy()
        changed['bf-return-checks']=changed['bf-return-checks'].replace(',stdcall,',',cdecl,',1)
        with self.assertRaisesRegex(ValueError,'return ABI mismatch'):
            report(changed)

    def test_open_paths_block_approval(self):
        rows=[dict(r) for r in self.rows]
        row=next(r for r in rows if r['calls'] and r['resolved'])
        row['failure']='allocation failure untested'
        group=inventory(rows)[row['project'],row['dll']]
        for field in ('open_dynamic','open_observed','open_errors'):
            self.assertGreaterEqual(group[field],1)
