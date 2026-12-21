"""Test the PE bitmap loader with the consumer's software GDI model and blitter."""
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]


def fixture(project):
    kit=project/'tools/vendor/recomp-kit/runtime'
    startup=(project/'runtime/startup.cpp').read_text()
    def section(text,start,end):
        i=text.index(start)
        return text[i:text.index(end,i)]
    def body(text,start):
        return section(text,start,'\n}')+'\n}\n'
    def read(name):
        raw=(kit/name).read_bytes()
        if raw!=(ROOT/'vendor/recomp-kit/runtime'/name).read_bytes():raise ValueError('different GDI source '+name)
        return raw.decode()
    src=read('gdi32.cpp')
    draw=read('gdi32_draw.cpp')
    imports=read('imports.cpp')
    init=body(imports,'void imports_init()')
    order=['imports_register(g_misc_shims,','    gdi_model_register();','gdi::register_draw();']
    locations=[init.index(x) for x in order]
    if locations!=sorted(locations) or 'registry()[k] = s;' not in body(imports,'void imports_register('):
        raise ValueError('unexpected GDI registration order')
    # The stock object in misc.cpp is replaced by the GDI model during imports_init.
    code=section(src,'using namespace gdi;\nnamespace {\n\nstruct Dib','uint32_t gdi_image_mask(')
    code+=body(src,'bool gdi_decode_image(')
    code+=section(src,'void g_DeleteObject(', 'void g_SetDIBColorTable(')
    code+=section(src,'namespace gdi {\nstd::map<uint32_t, DeviceContext> &dcs()', 'uint32_t gdi_window_dc(').split('namespace {\n// The visible child')[0]
    code+=body(src,'void stock_object(')
    code+=section(draw,'int32_t si(', 'void stretchblt(')
    for unit,sig,key,macro in ((src,'void gdi_model_register()', 'G("GetStockObject", 1, stock_object)','"GDI32.dll", name, n, fn'),
                               (draw,'void register_draw()', 'G("BitBlt", 9, bitblt)','"GDI32.dll", n, a, f')):
        register=body(unit,sig)
        if register.count(key)!=1 or macro not in register or 'imports_register(shims,' not in register:
            raise ValueError('unexpected GDI binding '+key)
        code+=section(register,'#define G(', '    static const ImportShim shims[]')
        code+='static const ImportShim '+('stock' if unit is src else 'copy_bits')+'='+key+';\n#undef G\n'
    begin='if (continue_startup) {\n        const ImportShim bitmap_resources[]'
    table=section(startup,begin,'\n    }')+'\n    }'
    gate=section(startup,'static constexpr const char *legacy_crt','static bool allowed(')+body(startup,'static bool allowed(')
    if startup.count('#include "guest_bitmap.hpp"')!=1:raise ValueError('bitmap adapter missing')
    for name in ('guest_bitmap.hpp','pe_resources.hpp'):
        if (project/'runtime'/name).read_bytes()!=(ROOT/'runtime'/name).read_bytes():
            raise ValueError('different PE resource adapter '+name)
    words=json.loads((ROOT/'tests/pe_image.json').read_text())
    code+='static constexpr unsigned image_words[][2]={'+','.join('{%du,%du}'%(a,b) for a,b in words)+'};\n'
    return {'bitmap-bodies.inc':code.encode(),'guest-table.inc':table.encode(),'guest-policy.inc':gate.encode()}


ROUTES={
    ('user32.dll','LoadBitmapA'):(2,'HBITMAP','runtime/guest_bitmap.hpp::guest_load_bitmap',
        'Mapped PE32 RT_BITMAP by ID or ANSI name, 32-bit DIB. No OEM table.'),
    ('gdi32.dll','GetStockObject'):(1,'HGDIOBJ','gdi32.cpp::stock_object',
        'Brush and pen handles. GDI registration replaces misc.cpp::g_GetStockObject.'),
    ('gdi32.dll','BitBlt'):(9,'WINBOOL','gdi32_draw.cpp::bitblt',
        'Software memory DCs, SRCCOPY, PATCOPY, SRCINVERT, clipping and same-DC copy.'),
}


def attach(rows,evidence):
    if not evidence.get('bitmap'):raise ValueError('missing bitmap evidence')
    pending=set(ROUTES)
    for row in rows:
        key=row['dll'],row['api']
        if row['project']!='ReMaple' or key not in ROUTES:continue
        width,result,location,scope=ROUTES[key]
        stock=key[1]=='GetStockObject'
        loader=key[1]=='LoadBitmapA'
        entries=row.get('project_bindings',[])
        if (key not in pending or row.get('status') in ('stub','conflict')
                or any(row.get(k) for k in ('duplicate','isolated','opt_in','abi_only','guest_export','calls'))
                or row['words']!=width or row['convention']!='stdcall' or row['returns']!=result
                or row['argument_bits']!=[32]*width or sorted(row['owners'])!=([] if stock else ['MapleStory.exe'])
                or bool(row['resolved'])!=stock or row['absent']
                or (row.get('implementation') or '')!=('misc.cpp::g_GetStockObject' if stock else '')
                or len(entries)!=int(loader) or loader and (
                    entries[0].get('source')!='runtime/startup.cpp'
                    or entries[0].get('handler')!='guest_load_bitmap' or entries[0].get('arguments')!='2')):
            raise ValueError('unexpected bitmap binding '+str(key))
        pending.remove(key)
        row['resource_location' if loader else 'implementation']=location
        row.update(isolated='bitmap::'+location.split('::')[1],scope=scope,
                   error='FALSE' if result=='WINBOOL' else 'NULL',thread='guest',browser='graphics',blocking=False)
    if pending:raise ValueError('missing bitmap imports '+str(pending))
