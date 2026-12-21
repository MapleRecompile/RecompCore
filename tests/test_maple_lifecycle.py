import json
from pathlib import Path
import unittest

from tools import maple_taskmem,maple_pcom
from tools.maple_lifecycle import CASES,CALLBACKS,attach
from tools.api_ledger import check_called_shape,checked_blocking,classify

BASE=Path(__file__).resolve().parents[1]/'docs/baselines'


def inputs(suite):
    task=suite is maple_taskmem
    rows=[]
    for api in (suite.NAMES if task else suite.ENTRIES):
        rows.append(dict(project='ReMaple',api=api,dll=suite.DLL,status='unverified',
                         guest_export='guest export '+suite.DLL+'!'+api,
                         calls={},absent={},resolved={'chrome-offline':1},
                         convention='stdcall' if task else None,words=CASES[api][0] if task else None,
                         declaration=('i386 stack reads + callee cleanup' if task else
                                      'i386 plain RET, no proven stack inputs, convention unresolved')))
    name='maple-taskmem.json' if task else 'maple-pcom.json'
    return rows,json.loads((BASE/name).read_text())


class GuestLifecycle(unittest.TestCase):
    def test_evidence(self):
        for suite in maple_taskmem,maple_pcom:
            rows,report=inputs(suite)
            attach(rows,suite,report)
            for row in rows:
                check_called_shape(row,partial=True)
                self.assertEqual(classify(row,{})[0],'partial')
                wait=checked_blocking(row,partial=True)
                callback=CALLBACKS.get(row['api'])
                self.assertEqual(wait,'callback: '+callback if callback else True)
                self.assertEqual(row['argument_bits'],[32]*CASES[row['api']][0])

    def test_allocator_transfers(self):
        for api in maple_taskmem.NAMES:
            rows,report=inputs(maple_taskmem)
            report['results'][api]['access_violations']+=1
            with self.assertRaisesRegex(ValueError,'fault checks'):
                attach(rows,maple_taskmem,report)

    def test_binding_changes(self):
        for suite in maple_taskmem,maple_pcom:
            for change in [dict(words=10),dict(status='conflict'),dict(duplicate=True),
                           dict(guest_export='other'),dict(resolved={}),dict(calls={'scene':1}),
                           dict(abi_only='legacy'),dict(implementation='other')]:
                rows,report=inputs(suite)
                rows[-1].update(change)
                with self.subTest(suite=suite,change=change),self.assertRaises(ValueError):
                    attach(rows,suite,report)

    def test_incomplete_run(self):
        for suite in maple_taskmem,maple_pcom:
            for patch in [dict(calls=0),dict(instructions=0),dict(instructions=True)]:
                rows,report=inputs(suite)
                report['results'][rows[0]['api']].update(patch)
                with self.assertRaises(ValueError):
                    attach(rows,suite,report)
            rows,report=inputs(suite)
            with self.assertRaises(ValueError):
                attach(rows[1:],suite,report)
            rows,report=inputs(suite)
            with self.assertRaises(ValueError):
                attach(rows+rows[:1],suite,report)
