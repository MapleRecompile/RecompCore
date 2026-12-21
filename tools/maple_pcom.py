"""Check the no-stack-argument PCOM lifecycle paths in the relocated client."""
import hashlib
import json
from pathlib import Path
from tools.maple_exports import ROOT,block_reader,run_fixture

DLL='pcom.dll'
ENTRIES={'PcInitModule':0x104da,'PcFreeUnusedLibraries':0x106a1,'PcTermModule':0x10634}
BASE=0x10000000


def run(project):
    import pefile
    root=project/'tools/bin/s3'
    record=json.loads((root/'dll-inputs-media.json').read_text())['PCOM.dll']
    data=(root/'client/PCOM.dll').read_bytes()
    if record['base']!=BASE or hashlib.sha256(data).hexdigest()!=record['sha256']:
        raise ValueError('unexpected PCOM lifecycle image')
    with pefile.PE(data=data) as pe:
        table={i.name.decode():i.address for i in pe.DIRECTORY_ENTRY_EXPORT.symbols
               if i.name and not i.forwarder}
        if pe.FILE_HEADER.Machine!=0x14c or not ENTRIES.items()<=table.items():
            raise ValueError('unexpected lifecycle exports')
        # PcTermModule calls PcFreeUnusedLibraries directly without pushing arguments.
        if pe.get_data(0x10663,10).hex()!='e89420ffffe834000000':
            raise ValueError('unexpected cache cleanup call')
        pe.relocate_image(BASE)
        image=pe.get_memory_mapped_image()
    if len(image)>record['size']:raise ValueError('unexpected lifecycle image size')
    exe=(root/'client/MapleStory.exe').read_bytes()
    if hashlib.sha256(exe).hexdigest()!=json.loads((project/'runtime/v083/boot-seeds.json').read_text())['image_sha256']:
        raise ValueError('unexpected PCOM caller')
    with pefile.PE(data=exe,fast_load=True) as pe:
        for rva,name in [(0x395fdd,'PcInitModule'),(0x39609b,'PcTermModule')]:
            tail=('57ff15bc00af003bc67507bbf9010480eb08ffd08bd8' if name=='PcInitModule'
                  else 'ff35e80cbf00ff15bc00af0085c07402ffd0ff35e80cbf00')
            address=int.from_bytes(pe.get_data(rva+1,4),'little')-pe.OPTIONAL_HEADER.ImageBase
            if (pe.get_data(rva,1)!=b'\x68' or pe.get_string_at_rva(address)!=name.encode()
                    or pe.get_data(rva+5,len(tail)//2).hex()!=tail):
                raise ValueError('unexpected no-argument caller '+name)
    blocks,block=block_reader(project)
    for offset in (*ENTRIES.values(),0x26fc,0x107d7,0x4b87,0xa3a7,0xa3ff,0x10d06,
                   0x109bc,0x1085c,0x4c85,0x10cb0,0x10d31):
        block(BASE+offset)
    source=f'constexpr U image_base={BASE},image_size={len(image)};\n'
    source+=''.join(f'constexpr U {name}={BASE+offset};\n' for name,offset in ENTRIES.items())
    source+='\n'.join(blocks.values())
    source+='\nstatic const Block blocks[]={'+','.join(f'{{0x{k:x},fn_{k:08x}}}' for k in blocks)+'};\n'
    return run_fixture(project,{DLL:image},source.encode(),'maple_pcom',ENTRIES,
                       ('calls','instructions'),[Path(__file__),ROOT/'tests/maple_client.hpp'])
