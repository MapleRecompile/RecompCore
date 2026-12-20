"""Wasm terminal-call lowering and weighted dispatch layout from ReBF2."""
from collections import Counter, defaultdict
import re

# A generated terminal CALL has already pushed the guest return address.
# The driver ordinarily discards the following artificial jump. Express
# that here only for the two exact tail forms emitted by the translator.
call_line = (
    r'        (?:if \(t_ - GUEST_SHIM_BASE < GUEST_SHIM_END - GUEST_SHIM_BASE && !recomp_frame_watch\) '
    r'recomp_shim_call\(c, t_\); else recomp_call\(c, (t_)\);|recomp_call\(c, (0x[0-9a-f]+u)\);)\n')
call_tail = re.compile(call_line +
    r'    \}\n    c->eip = 0x[0-9a-f]+u; recomp_jump\(c, 0x[0-9a-f]+u\); return;\n\Z')


# Some exported calls have no synthetic jump. The translator emits
# unknown_call after the real call, which the driver ignores when pending.
# Only consume that marker as part of the complete known tail.
remaining_call = re.compile(
    r'(        c->r\[4\] -= 4; wr32\(c->r\[4\], 0x[0-9a-f]+u\);\n)' +
    call_line +
    r'(?:    \}\n    c->eip = 0x[0-9a-f]+u; recomp_jump\(c, 0x[0-9a-f]+u\); return;\n'
    r'|        recomp_unknown_call\(c, 0x[0-9a-f]+u\); return;\n    \}\n)')


# Only the translator's unsigned 32-bit ADD/SUB and CMP templates.
# The wrapped result and both operands are still live at the flag write.
_carry32 = re.compile(
    r'(uint32_t a_ = [^;\n]+, b_ = [^;\n]+;\n'
    r'        uint64_t rf_ = \(uint64_t\)a_ ([-+]) b_;\n'
    r'        uint32_t r_ = \(uint32_t\)rf_ & 0xffffffffu;\n'
    r'(?:        (?:c->r\[[0-7]\] = r_|wr32\(ad_, \(uint32_t\)\(r_\)\));\n)?'
    r'        c->eflags_cf = )\(uint32_t\)\(\(rf_ >> 32\) & 1u\);')


def carry32(source):
    return _carry32.sub(lambda m: m[1]+('a_ < b_;' if m[2]=='-' else 'r_ < a_;'),source)


def direct_calls(source):
    if 'recomp_call(' in source:
        source = remaining_call.sub(
            lambda m: m[1] + '        c->eip = ' + (m[2] or m[3]) + '; return;\n    }\n', source)
    if 'recomp_call(' in source or 'recomp_shim_call(' in source:
        raise ValueError('unrecognized deferred call')
    return source


def call_site(body):
    if body.count('recomp_call(')==1:
        tail = call_tail.search(body)
        if tail:
            push = re.search(r'c->r\[4\] -= 4; wr32\(c->r\[4\], (0x[0-9a-f]+)u\);\n\Z', body[:tail.start()])
            if push:
                return tail,int(push[1],16)
    return None,None


def lower_call(body):
    tail,_ = call_site(body)
    if not tail:
        return body
    target = tail[1] or tail[2]
    return body[:tail.start()] + f'        c->eip = {target}; return;\n    }}\n'


def clusters(weights, max_nodes=10000, width=32):
    # Greedy weighted union, keeping the strongest successors in the
    # same function. Block targets are hints only, never executable input.
    groups = {}
    undirected = Counter()
    for (a,b), freq in weights.items():
        undirected[min(a,b),max(a,b)] += freq
    for (a,b), _ in undirected.most_common():
        left, right = groups.get(a, [a]), groups.get(b, [b])
        if left is right or len(left)+len(right)>width:
            continue
        if len(groups)+(a not in groups)+(b not in groups)>max_nodes:
            continue
        group = left+right
        for pc in group:
            groups[pc] = group
    links = defaultdict(list)
    for (a,b), freq in weights.most_common():
        if a in groups and groups[a] is groups.get(b) and len(links[a])<3:
            links[a].append(b)
    return [[[pc,*links[pc]] for pc in sorted(g)] for a,g in groups.items() if a==g[0]]


def select(groups, profiles, labels):
    if len(profiles)<2:
        raise ValueError('need independent profiles')
    owners={r[0]:g[0][0] for g in groups if len(g)>=6 for r in g}
    common=None
    for profile in profiles:
        calls=defaultdict(Counter)
        for stage in profile['stages']:
            if stage['label'] not in labels:
                continue
            for entry,_,_,count,_ in stage['dispatchEdges']['top']:
                if entry in owners:
                    calls[owners[entry]][entry]+=count
        picks=set()
        for owner,counts in calls.items():
            pc,n=counts.most_common(1)[0]
            if n>=32 and 5*n>=3*sum(counts.values()):
                picks.add(pc)
        common=picks if common is None else common & picks
    return sorted(common)


