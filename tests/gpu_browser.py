"""Serve only the selected renderer sources with cross-origin isolation."""
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import argparse
from threading import Thread
from chrome import ROOT, browser

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('bf',type=Path)
parser.add_argument('maple',type=Path)
mode=parser.add_mutually_exclusive_group()
mode.add_argument('--managed',action='store_true')
mode.add_argument('--matrix',action='store_true')
mode.add_argument('--soak',action='store_true',help='repeat the matrix for 300 rounds per mode, one second apart')
args=parser.parse_args()
bf,maple=args.bf/'web',args.maple/'web'
matrix=args.matrix or args.soak
fixture='managed_browser.js' if args.managed else 'gpu_matrix.js' if matrix else 'gpu_browser.js'
files = {'/gpu.mjs': maple/'gpu.mjs','/tiles.mjs': maple/'tiles.mjs',
         '/bf/d3d9.mjs': bf/'d3d9.mjs','/bf/gpu.mjs': bf/'gpu.mjs','/bf/replay.mjs': bf/'replay.mjs',
         '/variants.mjs': ROOT/'web/variants.mjs', '/cache.mjs': ROOT/'web/pipelines.mjs'}
files.update({f'/bf/{name}.mjs':bf/(name+'.mjs') for name in ('render_queue','render_worker')})
files.update({f'/bf/gpu/{path.name}':path for path in (bf/'gpu').glob('*.js') if not path.is_symlink()})


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == '/':
            body = ('<!doctype html><body><script type=module>window.result=(async()=>{\n'
                    + ('const rounds=300; ' if args.soak else 'const rounds=1; ' if matrix else '')
                    + (ROOT/'tests'/fixture).read_text()+'\n})();</script>').encode()
            mime = 'text/html'
        elif self.path in files:
            body = files[self.path].read_bytes()
            if matrix and self.path=='/gpu.mjs':
                # Expose the presenter cache only in this isolated HTTP response.
                marker=b'const cache=new CorePipelines().bind(device)'
                assert body.count(marker)==1
                body=body.replace(marker,marker+b'; globalThis.inspectCache(cache,()=>warm.run(getPipeline,{budgetMs:Infinity}))')
            if self.path=='/bf/render_worker.mjs':
                # This command exists only in the private browser fixture.
                body+=b'''
const handleTestMessage=self.onmessage
self.onmessage=e=>{
    if(e.data.op!=='test-loss')return handleTestMessage(e)
    work=work.then(async()=>{
        const {device,host}=gpu.executor
        device.destroy()
        await device.lost
        await host.recover()
    }).catch(fail)
}
'''
            mime = 'text/javascript'
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header('Content-Type',mime)
        self.send_header('Cross-Origin-Opener-Policy','same-origin')
        self.send_header('Cross-Origin-Embedder-Policy','require-corp')
        self.end_headers()
        self.wfile.write(body)

    def log_message(self,*args):
        pass


with HTTPServer(('127.0.0.1',0),Handler) as server:
    thread = Thread(target=server.serve_forever)
    thread.start()
    try:
        print(browser('',timeout_seconds=2400 if args.soak else 40,url=f'http://127.0.0.1:{server.server_port}/'))
    finally:
        server.shutdown()
        thread.join()
