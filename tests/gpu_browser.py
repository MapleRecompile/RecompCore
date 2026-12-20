"""Serve only the selected renderer sources with cross-origin isolation."""
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import sys
from threading import Thread
from chrome import ROOT, browser

managed=sys.argv[-1:] == ['--managed']
bf,maple = [Path(path)/'web' for path in (sys.argv[1:-1] if managed else sys.argv[1:])]
fixture='managed_browser.js' if managed else 'gpu_browser.js'
files = {'/gpu.mjs': maple/'gpu.mjs','/tiles.mjs': maple/'tiles.mjs',
         '/bf/d3d9.mjs': bf/'d3d9.mjs','/bf/gpu.mjs': bf/'gpu.mjs','/bf/replay.mjs': bf/'replay.mjs',
         '/variants.mjs': ROOT/'web/variants.mjs', '/cache.mjs': ROOT/'web/pipelines.mjs'}
files.update({f'/bf/{name}.mjs':bf/(name+'.mjs') for name in ('render_queue','render_worker')})
files.update({f'/bf/gpu/{path.name}':path for path in (bf/'gpu').glob('*.js') if not path.is_symlink()})


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == '/':
            body = ('<!doctype html><body><script type=module>window.result=(async()=>{\n'
                    + (ROOT/'tests'/fixture).read_text()+'\n})();</script>').encode()
            mime = 'text/html'
        elif self.path in files:
            body = files[self.path].read_bytes()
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
        print(browser('',url=f'http://127.0.0.1:{server.server_port}/'))
    finally:
        server.shutdown()
        thread.join()
