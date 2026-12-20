import unittest
from tools.msvc_signatures import annotate, signature


class MsvcImports(unittest.TestCase):
    def test_slots(self):
        self.assertEqual(signature('?f','public: virtual bool __thiscall X::f(char, double, unsigned __int64, bool &) const'),
                         ('thiscall',[32,64,64,32],'bool'))
        self.assertEqual(signature('??0X','public: __thiscall X::X(void)'),('thiscall',[],'this'))
        self.assertEqual(signature('??1X','public: virtual __thiscall X::~X(void)'),('thiscall',[],'void'))
        self.assertEqual(signature('?f','void * __cdecl f(class A<B, C<D, E>> const &, short)'),
                         ('cdecl',[32,32],'void *'))

    def test_outer_pointer_width(self):
        self.assertEqual(signature('?f','bool __thiscall X::f(class Y **, int)'),('thiscall',[32,32],'bool'))
        self.assertEqual(signature('?f','void __cdecl f(void (__cdecl *)(bool, char const *))'),
                         ('cdecl',[32],'void'))
        self.assertIsNone(signature('?f','class T __cdecl f(void (__cdecl *)(int))'))
        self.assertIsNone(signature('?f','void __cdecl f(int, void (__cdecl *)(int))'))

    def test_uncertain(self):
        for text in ('int x','int __fastcall f(int)','int __cdecl f(int, ...)',
                     'void __cdecl f(void (__thiscall X::*)(int))','void __cdecl f(class X)',
                     'struct X __thiscall Y::f(void)','void __cdecl f(enum Flag)'):
            self.assertIsNone(signature('?f',text))
        with self.assertRaises(ValueError):
            signature('?f','void __cdecl f(class T<A, B &)')

    def test_crosscheck(self):
        row=dict(owners=['x'],api='?f',calls={})
        table={'?f':'unsigned int __cdecl f(double)'}
        annotate([row],table)
        self.assertEqual(row['words'],2)
        self.assertEqual(row['argument_bits'],[64])
        for change in (dict(words=1),dict(convention='stdcall'),dict(argument_bits=[32,32])):
            with self.assertRaises(ValueError):
                annotate([dict(row,**change)],table)
        with self.assertRaises(ValueError):
            annotate([row],{})

    def test_hidden_result(self):
        from tools.msvc_signatures import annotate_returns
        table={'?f':'class T __thiscall X::f(int) const','?g':'class T __cdecl g(double const &)'}
        rows=[dict(project='ReBF2',dll='a.dll',api=k,owners=['client']) for k in table]
        def apply(pop,reads):
            evidence={'a.dll':{'entries':{'?f':dict(pop=pop),'?g':dict(pop=0,reads=reads)}}}
            result=[dict(r) for r in rows]
            annotate_returns(result,table,evidence)
            return result
        self.assertEqual([r['argument_bits'] for r in apply(8,2)],[[32,32],[32,32]])
        for args in [(4,2),(8,1)]:
            with self.assertRaises(ValueError):
                apply(*args)
