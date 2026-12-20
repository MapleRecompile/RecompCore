import unittest
from maple_heap import track_private, WORDS, compare_heap, verify


def trace():
    return dict(counts=[f'S8_API KERNEL32.dll!{op} 1' for op in WORDS],
                heaps=['S11_HEAP '+op+' 00000000'*(7+n) for op,n in WORDS.items()])


class HeapTrace(unittest.TestCase):
    def test_capacity(self):
        heaps={}
        def call(op,*values):
            track_private(heaps,op,['0']*6+[format(v,'08x') for v in values])
        call('HeapCreate',3,0,0,1)
        call('HeapAlloc',100,3,0,4080)
        call('HeapAlloc',200,3,0,0)
        call('HeapReAlloc',0,3,0,100,4097)
        call('HeapSize',4080,3,0,100)
        with self.assertRaisesRegex(ValueError,'incorrect'):
            call('HeapSize',4097,3,0,100)
        with self.assertRaisesRegex(ValueError,'reused'):
            call('HeapAlloc',100,3,0,1)
        call('HeapFree',1,3,0,200)
        call('HeapReAlloc',300,3,0,100,4096)
        with self.assertRaisesRegex(ValueError,'capacity'):
            call('HeapAlloc',400,3,0,1)
        call('HeapDestroy',1,3)
        self.assertFalse(heaps)

    def test_counts(self):
        guest=trace()
        self.assertEqual(verify(guest),guest['heaps'])
        for key in ('counts','heaps'):
            for change in (lambda rows: rows.pop(),lambda rows: rows.append(rows[0])):
                guest=trace()
                change(guest[key])
                with self.assertRaises(ValueError):
                    verify(guest)

    def test_missing_both(self):
        guest=trace()
        for rows in guest.values():
            rows[:]=[row for row in rows if 'HeapAlloc' not in row]
        with self.assertRaises(ValueError):
            verify(guest)

    def test_in_place(self):
        guest=trace()
        index=list(WORDS).index('HeapReAlloc')
        fields=guest['heaps'][index].split()
        fields[10:12]=['00000018','00001000']
        for result in ('00000000','00001000','00002000'):
            fields[8]=result
            guest['heaps'][index]=' '.join(fields)
            if result=='00002000':
                with self.assertRaisesRegex(ValueError,'in-place'):
                    verify(guest)
            else:
                verify(guest)

    def test_payload(self):
        guest=trace()
        guest['heaps'].reverse()
        with self.assertRaisesRegex(ValueError,'heap calls changed'):
            compare_heap(trace(),guest)
        index=list(WORDS).index('HeapReAlloc')
        for field in range(2,13):
            guest=trace()
            fields=guest['heaps'][index].split()
            fields[field]='00000001'
            guest['heaps'][index]=' '.join(fields)
            with self.assertRaisesRegex(ValueError,'heap calls changed'):
                compare_heap(trace(),guest)

    def test_malformed(self):
        for suffix in ('x',' 00000000',' 01'):
            guest=trace()
            guest['heaps'][0]+=suffix
            with self.assertRaisesRegex(ValueError,'malformed'):
                verify(guest)
