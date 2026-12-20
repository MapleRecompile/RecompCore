// Run with Node 22+ from any directory. Archive metadata, never binary content.
import {readFileSync} from 'node:fs'
import {createHash} from 'node:crypto'
import {execFileSync} from 'node:child_process'
import {join} from 'node:path'
const [bf,maple]=process.argv.slice(2)
if (!bf || !maple) throw Error('usage: node tools/baseline.mjs BF_ROOT MAPLE_ROOT')
function command(bin,...args){return execFileSync(bin,args,{encoding:'utf8'}).trim().split('\n')[0]}
const result={node:process.version,emcc:command('emcc','--version'),python:command('python3','--version'),projects:[]}
for(const [root,files] of [[bf,['web/bf2fx.wasm','web/codec.wasm','web/vertex.wasm']],[maple,['wasm/bin/v083-startup.wasm']]]){
  const project={artifacts:[]}
  for(const file of files){
    const bytes=readFileSync(join(root,'build',file))
    const module=new WebAssembly.Module(bytes)
    const imports=WebAssembly.Module.imports(module), exports=WebAssembly.Module.exports(module)
    const sha=data=>createHash('sha256').update(data).digest('hex')
    project.artifacts.push({file,bytes:bytes.length,sha256:sha(bytes),imports:imports.length,exports:exports.length,
      abi:sha(JSON.stringify([imports,exports])),memories:[...imports,...exports].filter(x=>x.kind==='memory')})
  }
  result.projects.push(project)
}
console.log(JSON.stringify(result,null,2))
