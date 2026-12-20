"""Translate a verified contiguous x86 block. The caller owns the targets."""
def translate_block(kit, engine, run):
    image = engine.image
    if not run:
        raise ValueError('empty block')
    start = run[0][0]
    end = start
    for rva, size in run:
        if rva != end or not 1 <= size <= 15 or rva < 0 or rva+size > len(image.data):
            raise ValueError(f'invalid instruction at {rva:#x}')
        end += size
    image.md.detail = True
    decoded = list(image.md.disasm(image.data[start:end], image.base+start))
    if [(i.address-image.base,i.size) for i in decoded] != list(map(tuple,run)):
        raise ValueError(f'decode mismatch at {start:#x}')
    fn = kit.Function(image.base+start,'code',end-start,[image.to_insn(i) for i in decoded])
    fn.fallthrough = [image.base+rva+size for rva,size in run]
    engine.prepare(fn)
    return engine.translate(fn)
