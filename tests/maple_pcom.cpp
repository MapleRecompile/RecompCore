#define GUEST_SIZE 0x10100000u
#include "maple_client.hpp"

constexpr U initialized=0x1001ca84,root=0x1001ca90,obj=0x50000,vt=0x51000;
constexpr U bucket=0x53000,node=0x54000,library=0x55010,refs=library-12;
static U paths,releases,depth,busy;
static bool path_ok;
static void check_guest_state(){
    for(U lock:{0x1001ca88,0x1001caac,0x1001cacc})
        assert(!rd32(lock)&&!rd32(lock+4));
}
void recomp_call(X86 *c,U pc){
    for(auto b:blocks)if(pc==b.pc){
        if(pc==PcFreeUnusedLibraries&&rd32(0x1001cab0)==1)++depth;
        return b.fn(c);
    }
    U n=1,value=0;
    switch(pc){
    case 0x10021138:
        assert(gm_valid(arg(c,0),36));
        memset(g_mem+arg(c,0),0,36);wr32(arg(c,0)+20,2);break;
    case 0x10020fe4:
        assert(arg(c,0)==image_base&&arg(c,2)==260&&gm_valid(arg(c,1),260));
        ++paths;n=3;
        if(path_ok){strcpy((char*)g_mem+arg(c,1),"PCOM.dll");value=8;}
        break;
    case 0x10013004:
        assert(arg(c,0)==refs&&rd32(refs)==1);wr32(refs,2);value=2;break;
    case 0x10013000:
        assert(arg(c,0)==refs&&rd32(refs)==2);wr32(refs,1);value=1;break;
    case 0x56000:
        assert(rd32(refs)==2&&rd32(0x1001cab0)==1&&rd32(0x1001cad0)==1);
        n=0;value=1;++busy;break; // DllCanUnloadNow returns S_FALSE
    case 0x52000:
        assert(arg(c,0)==obj&&!rd32(root)&&rd32(root-4)==1);
        ++releases;break;
    default:fprintf(stderr,"unexpected call %x\n",pc);abort();
    }
    set_eax(c,value);c->eip=rd32(c->r[4]);c->r[4]+=4+4*n;
}
int main(){
    load_image();
    wr32(0x10021138,0x10021138);wr32(0x10020fe4,0x10020fe4);
    wr32(0x1001ca24,image_base);
    Entry init{"PcInitModule",PcInitModule};
    Entry cleanup{"PcFreeUnusedLibraries",PcFreeUnusedLibraries};
    Entry term{"PcTermModule",PcTermModule};
    assert(init({})==0x800401f9&&!rd32(initialized)&&paths==1);
    path_ok=true;
    assert(!init({})&&rd32(initialized)==1&&paths==2);
    assert(init({})==1&&rd32(initialized)==1&&paths==2);
    cleanup({});
    wr32(0x1001ca98,bucket);wr32(0x1001ca9c,3);
    cleanup({});
    assert(!depth&&rd32(initialized)==1);
    wr32(0x10013000,0x10013000);wr32(0x10013004,0x10013004);
    wr32(0x1001ca9c,1);wr32(bucket,node);wr32(node+16,library);
    wr32(refs,1);wr32(library+12,0x56000);
    cleanup({});
    assert(busy==1&&rd32(bucket)==node&&rd32(refs)==1);
    wr32(bucket,0);
    wr32(obj,vt);wr32(vt+8,0x52000);wr32(root,obj);
    term({});
    assert(depth==1&&!rd32(initialized)&&!rd32(root)&&releases==1);
    term({});
    assert(depth==2&&!rd32(initialized)&&!rd32(root)&&releases==1);
    init.report();cleanup.report();term.report();
    free(g_mem);
}
