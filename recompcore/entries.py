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


def compile_missing(g, missing, known):
    import re
    g.selected.clear()
    g.addrs.clear()
    g.recovered.clear()
    g.decode_errors = {}
    for pc in sorted(missing):
        g.scan(pc)
    # Compile each owner independently. Existing functions keep their original
    # entry; newly exposed inner labels get their own checked entry wrappers.
    groups = g.selected
    entries, returns, chunks = set(), set(), []
    for owner, group in groups.items():
        # An undecodable sibling must not suppress a verified owner.
        g.decode_errors = {}
        g.selected = {owner: group}
        rows, ret, files, _, stats = g.generate()
        if stats["failed_functions"] or stats["emitted_traps"]:
            continue
        if len(files) != 1:
            raise ValueError('expected one shard per recovered owner')
        lines = next(iter(files.values()))
        pcs = [pc for pc, _ in rows]
        if len(pcs)!=len(set(pcs)):
            raise ValueError('duplicate recovered entry')
        fresh = set(pcs) - known - entries
        if not fresh:
            continue
        for line in lines[4:]:
            match = re.match(r"void fn_([0-9a-f]{8})\(", line)
            if match and int(match[1], 16) not in fresh:
                if "body_" not in line:
                    raise ValueError("Unexpected duplicate primary definition")
                continue
            chunks.append(line)
        returns.update(ret)
        entries.update(fresh)
    return entries, returns, chunks


def recover(targets, existing, graph_for, transfers, checked_cases=()):
    """Follow newly emitted transfers without scanning the same target twice."""
    entries, returns, chunks, attempted = set(), set(), [], set()
    pending = targets - existing
    while pending:
        groups = defaultdict(set)
        attempted.update(pending)
        for pc in sorted(pending):
            graph = graph_for(pc)
            if pc in checked_cases or boundary(graph, pc, set()):
                groups[graph].add(pc)
        pending = set()
        for graph, group in groups.items():
            fresh, ret, body = compile_missing(graph, group, existing | entries)
            entries.update(fresh)
            returns.update(ret)
            chunks.extend(body)
            pending.update(transfers('\n'.join(body).encode()))
        pending -= attempted | entries | existing
    # A valid initial target can still expose an invalid direct successor.
    # Never release a partial closure after the translator skipped that owner.
    rejected = attempted - existing - entries
    if rejected:
        raise ValueError(f'Unverified or untranslatable: {sorted(hex(pc) for pc in rejected)}')
    return entries, returns, chunks
