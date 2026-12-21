"""Translate the release path without replacing a consumer's active build."""
import json
from pathlib import Path
import sys

project=Path.cwd()
sys.path[:0]=[str(project/'tools/s6'),str(project/'tools/vendor')]
import entry_codegen as codegen

profile=codegen.st.read(project/'runtime/v083/boot-seeds.json')
entry=0x1049f600
helpers={0x104ae6f0,0x104c0cc0,0x104c3380}
roots={entry}|helpers
if (hex(entry) not in profile['candidate_entries']
        or not {hex(pc) for pc in helpers}<=set(profile['direct_closure_candidates'])):
    raise ValueError('missing NMCO release seeds')
graph=codegen.Images().graph(entry)
graph.collect(sorted(roots),(),len(roots),recover_switch_cases=True)
table,returns,sources,_,stats=graph.generate()
if stats['failed_functions'] or stats['emitted_traps'] or {pc for pc,_ in table}!=roots:
    raise ValueError('untranslated NMCO release')
body='\n'.join(line for unit in sources.values() for line in unit[4:])
known={int(k,16) for k in codegen.ROW.findall((project/'generated/v083/src/dispatch.cpp').read_text())}
if codegen.transfers(body.encode())-known-roots:
    raise ValueError('missing NMCO dependency')
print(json.dumps([sorted(roots),body]))
