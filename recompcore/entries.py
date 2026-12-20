"""Pure entry checks. Never promote observed PCs without independent evidence."""
from collections import defaultdict


def boundary(g, pc, instructions):
    if not g.exe_code(pc):
        return False
    owner = g.owner(pc)
    if owner not in g.functions:
        return pc in instructions
    return any(ins.address == pc for start, end in g.functions[owner][1] if start <= pc < end
               for ins in g.image.md.disasm(g.bytes_at(start, end-start), start))


def verify_table(expected, actual, label='entries'):
    missing, extra = expected - actual, actual - expected
    if missing or extra:
        raise ValueError(f'{label}: {len(missing)} missing, {len(extra)} extra, '
                         f'samples {sorted(missing)[:4]} / {sorted(extra)[:4]}')


def repair_plan(module, observations, linked, validate, unit_for):
    """Observations are (image sha256, name, RVA, provenance). No file writes."""
    pending, rejected = defaultdict(set), []
    for digest, name, rva, source in observations:
        if (digest,name) != (module.digest,module.name):
            raise ValueError('wrong module version')
        pc = module.va(rva)
        if pc in linked:
            continue
        if not source or not validate(pc):
            rejected.append((rva,source))
            continue
        pending[rva].add(source)
    units = {unit_for(module.va(rva)) for rva in pending}
    if None in units:
        raise ValueError('missing translation unit')
    return dict(module=module.name,sha256=module.digest,
                entries=[(r,sorted(s)) for r,s in sorted(pending.items())],
                rejected=sorted(set(rejected)),units=sorted(units),dispatch=bool(units))
