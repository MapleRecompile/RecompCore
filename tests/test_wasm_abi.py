import tempfile
from pathlib import Path
import unittest
from recompcore.wasm_abi import check_abi, interface


def module(*,param=127,result=127,extra=False,table=2,shared=1,mutable=0,export_type=0):
    def section(tag,*payload):
        return bytes([tag,len(payload),*payload])
    name=b'__indirect_function_table'
    return (b'\0asm\1\0\0\0'+
        section(1,2+extra,*([96,0,0] if extra else []),96,1,param,1,result,96,0,0)+
        section(2,2,1,97,1,98,0,int(extra),1,97,1,99,2,shared,1,2)+
        section(3,1,int(extra)+export_type)+
        section(4,1,112,1,table,table)+
        section(6,1,127,mutable,65,0,11)+
        section(7,3,1,102,0,1,len(name),*name,1,0,1,103,3,0)+
        section(10,1,3,0,0,11))


class WasmABI(unittest.TestCase):
    def test_declarations(self):
        with tempfile.TemporaryDirectory() as tmp:
            old,new=Path(tmp)/'old',Path(tmp)/'new'
            old.write_bytes(module())
            new.write_bytes(module(extra=True))
            check_abi(old,new)
            for patch in [dict(param=126),dict(result=125),dict(shared=3),dict(mutable=1),
                          dict(export_type=1),dict(table=1)]:
                new.write_bytes(module(**patch))
                with self.assertRaises(ValueError):
                    check_abi(old,new,grow_indirect_table=True)
            new.write_bytes(module(table=3))
            self.assertRaises(ValueError,check_abi,old,new)
            check_abi(old,new,grow_indirect_table=True)
            new.write_bytes(module()[:13])
            self.assertRaises(ValueError,interface,new)
