"""Update marked JS blocks in standalone distributions without adding HTTP routes."""
from pathlib import Path
import argparse
import re
from textwrap import indent

WEB = Path(__file__).resolve().parents[1] / 'web'
MARKED = re.compile(r'^([ \t]*)// RecompCore: ([a-z0-9_]+)\n.*?^\1// End RecompCore$', re.S | re.M)


def render(name, spaces=''):
    body = (WEB / (name+'.mjs')).read_text().strip().replace('export function ', 'function ').replace('export class ', 'class ')
    if name == 'uploads':
        body = body.removeprefix("import {corePitch} from './pitch.mjs'\n")
    return indent(f'// RecompCore: {name}\n{body}\n// End RecompCore', spaces)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('paths',nargs='+',type=Path)
    parser.add_argument('--write',action='store_true')
    args=parser.parse_args()
    for path in args.paths:
        source=path.read_text()
        updated,count=MARKED.subn(lambda m:render(m[2],m[1]),source)
        if not count or count != source.count('// RecompCore: '):
            raise ValueError(f'invalid markers in {path}')
        if updated!=source:
            if not args.write:
                raise SystemExit(f'outdated core code in {path}')
            path.write_text(updated)


if __name__=='__main__':
    main()
