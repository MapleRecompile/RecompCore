#pragma once
#include "gdi_image.h"
#include "pe_resources.hpp"

// ANSI RT_BITMAP names use the same PE and language selection as FindResourceA.
static void guest_load_bitmap(X86 *c){
    using namespace recompcore::pe;
    const auto fail=[c](unsigned code){set_last_error(code);set_eax(c,0);};
    const auto module=arg(c,0);
    if(!module)return fail(1814); // No OEM bitmap table.
    Lookup query(Action::find,0,0);
    if(!query.module(module))return fail(126);
    query.type.id=2;
    if(!query.name.read(arg(c,1),false))return fail(87);
    query.missing=1813;
    if(!query.directory()||!query.walk(0,0,true))return fail(1812);
    if(!query.entry)return fail(query.missing);
    GdiImage image;
    if(!gdi_decode_image(query.data,query.length,&image))return fail(13);
    const auto bitmap=gdi_image_bitmap(image);
    if(!bitmap)return fail(8);
    set_eax(c,bitmap);
}
