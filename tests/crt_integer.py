"""Compare the kit's actual parser against Core JS without building either game."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

root=Path(__file__).resolve().parents[1]
source=(Path(sys.argv[1])/'tools/vendor/recomp-kit/runtime/crt_strings.cpp').read_text()
start=source.index('uint32_t digit(')
end=source.index('template <unsigned U, unsigned Bits, bool Signed, bool Secure',start)
cases=[(token,base) for token in ('','  -','+0x','0x9ab!','0129','-0Xffffffff','\t+101a','Zz',
       '2147483648','-2147483649','-4294967295','4294967296','-9223372036854775808',
       '18446744073709551615','18446744073709551616','-'+'9'*100+'!') for base in range(38)]
js="""
import {coreParseInteger} from './web/crt.mjs'
import {readFileSync} from 'node:fs'
for(const [token,base] of JSON.parse(readFileSync(0))){
    const bytes=Buffer.concat([Buffer.alloc(64),Buffer.from(token),Buffer.alloc(1)])
    for(const [bits,signed,simple] of [[32,true],[32,false],[64,true],[64,false],[32,true,true]]){
        let error=123
        const {value,end}=coreParseInteger(bytes,64,simple?10:base,signed,bits,n=>error=n)
        console.log(value.toString(),simple?0:end,error)
    }
}
"""
expected=subprocess.check_output(['node','--input-type=module','-e',js],input=json.dumps(cases),
                                 cwd=root,text=True).splitlines()
assert len(expected)==len(cases)*5
with tempfile.TemporaryDirectory(prefix='core-integer-') as tmp:
    folder=Path(tmp)
    (folder/'integer.inc').write_text(source[start:end])
    (folder/'cases.inc').write_text(''.join('{%s,%d},\n'%(json.dumps(t),b) for t,b in cases))
    env=dict(os.environ,TMPDIR=tmp,EMCC_CORES='1',BINARYEN_CORES='1')
    for cc,command in [('c++',['./native']),('em++',['node','test.js'])]:
        subprocess.run([cc,'-std=c++20','-UNDEBUG','-I',tmp,root/'tests/crt_integer.cpp',
                        '-o',command[-1]],check=True,env=env,cwd=tmp)
        actual=subprocess.check_output(command,cwd=tmp,env=env,text=True).splitlines()
        for i,(want,got) in enumerate(zip(expected,actual,strict=True)):
            if want!=got:
                raise ValueError((cc,cases[i//5],i%5,want,got))
        print(cc,len(actual),'integer cases matched')
