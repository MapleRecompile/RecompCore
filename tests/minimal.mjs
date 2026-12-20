import {readFileSync} from 'node:fs'
import assert from 'node:assert/strict'
const {instance}=await WebAssembly.instantiate(readFileSync(new URL('../build/minimal/sample.wasm',import.meta.url)))
instance.exports._initialize()
for (const x of [0,35,-1,0x7fffffff,0xffffffff]) assert.equal(instance.exports.evaluate(x),(x+7)|0)
