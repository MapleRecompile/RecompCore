"""Exercise the client's task allocator using compiled guest blocks and an isolated heap."""
import hashlib
import json
from pathlib import Path

from tools.maple_exports import ROOT,block_reader,run_fixture

DLL='maplestory.exe'
NAMES=('ZtlTaskMemAllocImp','ZtlTaskMemFreeImp','ZtlTaskMemReallocImp')
HELPERS=(0x9f2511,0x9f253d,0x9f2566,0x403065,0x403166,0x403196,0x4031ed,0xa60b98,0xa60c00)


def run(project):
    import pefile
    data=(project/'tools/bin/s3/client/MapleStory.exe').read_bytes()
    expected=json.loads((project/'runtime/v083/boot-seeds.json').read_text())['image_sha256']
    if hashlib.sha256(data).hexdigest()!=expected:
        raise ValueError('unexpected task allocator image')
    with pefile.PE(data=data,fast_load=True) as pe:
        pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_EXPORT']])
        if pe.FILE_HEADER.Machine!=0x14c or pe.OPTIONAL_HEADER.ImageBase!=0x400000:
            raise ValueError('unexpected task allocator ABI')
        table={i.name.decode():0x400000+i.address for i in pe.DIRECTORY_ENTRY_EXPORT.symbols
               if i.name and not i.forwarder}
        image=pe.get_memory_mapped_image()
    if len(image)>0xb00000:raise ValueError('oversized client')
    blocks,block=block_reader(project)
    for name in NAMES:block(table[name])
    for pc in HELPERS:block(pc)
    source=f'constexpr U image_base=0x400000,image_size={len(image)};\n'
    source+=''.join(f'constexpr U {name}={table[name]};\n' for name in NAMES)
    source+='\n'.join(blocks.values())
    # The reallocator has a shared return block. Use its generated alternate entry.
    pc=0x9f2581
    src=(project/'generated/v083/src/boot_009f.cpp').read_text()
    entry='void fn_009f2581(X86 *RECOMP_CTX c) { body_009f2525(c, 0x9f2581u); }'
    if src.count(entry)!=1:raise ValueError('missing task memory return block')
    source+='\n'+entry+'\nstatic const Block blocks[]={'
    source+=','.join(f'{{0x{k:x},fn_{k:08x}}}' for k in [*blocks,pc])+'};\n'
    return run_fixture(project,{DLL:image},source.encode(),'maple_taskmem',NAMES,
                       ('calls','instructions','access_violations'),[Path(__file__),ROOT/'tests/maple_client.hpp'])
