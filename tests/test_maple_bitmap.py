import unittest

from tools.api_ledger import check_called_shape, classify
from tools.maple_bitmap import attach, ROUTES


def rows():
    result=[]
    for (dll,api),(width,returns,_,_) in ROUTES.items():
        stock=api=='GetStockObject'
        result.append(dict(project='ReMaple',dll=dll,api=api,words=width,returns=returns,
                           declaration='MinGW',convention='stdcall',argument_bits=[32]*width,
                           owners=[] if stock else ['MapleStory.exe'],status='ok',calls={},absent={},
                           resolved={'offline':2} if stock else {},
                           implementation='misc.cpp::g_GetStockObject' if stock else '',
                           project_bindings=[dict(source='runtime/startup.cpp',handler='guest_load_bitmap',
                                                  arguments='2')] if api=='LoadBitmapA' else []))
    return result


class BitmapContracts(unittest.TestCase):
    def test_scoped(self):
        items=rows()
        attach(items,{'bitmap':True})
        for item in items:
            check_called_shape(item,partial=True)
            self.assertEqual(classify(item,{})[0],'partial')
        self.assertEqual(items[1]['implementation'],'gdi32.cpp::stock_object')

    def test_drift(self):
        for i,change in [(0,dict(project_bindings=[])),(1,dict(implementation='unknown')),
                         (1,dict(resolved={})),(2,dict(argument_bits=[64]*9)),
                         (2,dict(duplicate=True)),(0,dict(returns='void'))]:
            with self.subTest(change=change),self.assertRaises(ValueError):
                items=rows()
                items[i].update(change)
                attach(items,{'bitmap':True})

    def test_incomplete(self):
        for items,evidence in [(rows(),{}),(rows()[1:],{'bitmap':True}),(rows()*2,{'bitmap':True})]:
            with self.assertRaises(ValueError):
                attach(items,evidence)
