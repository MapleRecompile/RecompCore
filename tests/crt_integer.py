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
for api,unit in [('_atoi64',1),('_wtoi64',2)]:
    if source.count(f'CRT("{api}", integer<{unit}, 64, true, true>)')!=1:
        raise ValueError('unexpected kit binding '+api)
cases=[(token,base) for token in ('','  -','+0x','0x9ab!','0129','-0Xffffffff','\t+101a','Zz',
       '2147483648','-2147483649','-4294967295','4294967296','-9223372036854775808',
       '18446744073709551615','18446744073709551616','9223372036854775807','9223372036854775808',
       '-9223372036854775809','+4294967297end',' -123４5','９9','-'+'9'*100+'!') for base in range(38)]
js="""
import {coreParseInteger,coreDecimal64} from './web/crt.mjs'
import {readFileSync} from 'node:fs'
for(const [token,base] of JSON.parse(readFileSync(0))){
    const bytes=Buffer.concat([Buffer.alloc(64),Buffer.from(token),Buffer.alloc(1)])
    for(const [bits,signed,simple] of [[32,true],[32,false],[64,true],[64,false],[32,true,true]]){
        let error=123
        const {value,end}=coreParseInteger(bytes,64,simple?10:base,signed,bits,n=>error=n)
        console.log(value.toString(),simple?0:end,error)
    }
    if(base===10)for(const wide of [false,true]){
        let error=123
        const src=wide?Buffer.concat([Buffer.alloc(64),Buffer.from(token,'utf16le'),Buffer.alloc(2)]):bytes
        const value=coreDecimal64(src,64,wide,n=>error=n)
        console.log(value.toString(),0,error)
    }
}
"""
expected=subprocess.check_output(['node','--input-type=module','-e',js],input=json.dumps(cases),
                                 cwd=root,text=True).splitlines()
labels=[(t,b,k) for t,b in cases for k in range(7 if b==10 else 5)]
assert len(expected)==len(labels)
with tempfile.TemporaryDirectory(prefix='core-integer-') as tmp:
    folder=Path(tmp)
    (folder/'integer.inc').write_text(source[start:end])
    (folder/'cases.inc').write_text(''.join('{%s,u%s,%d},\n'%(json.dumps(t),json.dumps(t),b) for t,b in cases))
    env=dict(os.environ,TMPDIR=tmp,EMCC_CORES='1',BINARYEN_CORES='1')
    for cc,command in [('c++',['./native']),('em++',['node','test.js'])]:
        subprocess.run([cc,'-std=c++20','-UNDEBUG','-I',tmp,root/'tests/crt_integer.cpp',
                        '-o',command[-1]],check=True,env=env,cwd=tmp)
        actual=subprocess.check_output(command,cwd=tmp,env=env,text=True).splitlines()
        for i,(want,got) in enumerate(zip(expected,actual,strict=True)):
            if want!=got:
                raise ValueError((cc,labels[i],want,got))
        print(cc,len(actual),'integer cases matched')
