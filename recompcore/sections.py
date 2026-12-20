"""Resolve actual PCs to uniquely owned sections across loaded modules."""
from bisect import bisect_right


class SectionIndex:
    def __init__(self, sections):
        self.ranges = {}
        for base, size, owner in sections:
            if base in self.ranges:
                raise ValueError('duplicate section')
            if not 0 <= base < base + size <= 2**32:
                raise ValueError('invalid section')
            self.ranges[base] = (base + size, owner)
        self.starts = sorted(self.ranges)
        if any(self.ranges[a][0] > b for a,b in zip(self.starts,self.starts[1:])):
            raise ValueError('ambiguous version')

    def owner(self, address, label='address'):
        pos = bisect_right(self.starts, address) - 1
        if pos < 0 or address >= self.ranges[self.starts[pos]][0]:
            raise ValueError('unmapped '+label)
        return self.ranges[self.starts[pos]][1]
