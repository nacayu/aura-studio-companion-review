"""Authenticated loopback bridge: MCP talks to the desktop's one BLE session."""
import json
import os
import secrets
import socket
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from scenes import data_dir

def endpoint_file(): return data_dir()/'desktop-bridge.json'

class Bridge:
    def __init__(self,dispatch):
        self.token=secrets.token_urlsafe(32); self.dispatch=dispatch; owner=self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args): pass
            def do_POST(self):
                if self.headers.get('Authorization') != 'Bearer '+owner.token:
                    self.send_error(403); return
                try:
                    length=int(self.headers.get('Content-Length','0'))
                    if not 0 < length <= 16384: raise ValueError('无效请求大小')
                    request=json.loads(self.rfile.read(length))
                    result=owner.dispatch(request)
                    payload=json.dumps({'result':result},ensure_ascii=False).encode('utf-8'); status=200
                except Exception as exc:
                    payload=json.dumps({'error':str(exc) or type(exc).__name__},ensure_ascii=False).encode('utf-8'); status=400
                self.send_response(status); self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(payload))); self.end_headers(); self.wfile.write(payload)
        self.server=ThreadingHTTPServer(('127.0.0.1',0),Handler); self.server.daemon_threads=True
        self.path=endpoint_file(); self.path.parent.mkdir(parents=True,exist_ok=True)
        # Write atomically: a reader that sees a half-written endpoint
        # file would wrongly conclude the desktop app is not running.
        temporary=self.path.with_suffix('.tmp')
        temporary.write_text(json.dumps({'port':self.server.server_port,'token':self.token}),encoding='utf-8')
        os.replace(temporary,self.path)
        self._closed=False
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True,name='aura-bridge'); self.thread.start()
    def close(self):
        if getattr(self,'_closed',False): return
        self._closed=True
        self.server.shutdown(); self.server.server_close()
        try:
            if json.loads(self.path.read_text(encoding='utf-8')).get('token')==self.token: self.path.unlink()
        except (OSError,ValueError): pass

def call(action, payload=None, timeout=45):
    """Return None if no desktop bridge is reachable; otherwise raise on errors."""
    try:
        data=json.loads(endpoint_file().read_text(encoding='utf-8'))
        port=data['port']; token=data['token']
        if type(port) is not int or not 1<=port<=65535 or not isinstance(token,str) or not token: return None
        req=urllib.request.Request(f'http://127.0.0.1:{port}/',data=json.dumps({'action':action,'payload':payload}).encode(),
                                   headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'},method='POST')
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req,timeout=timeout) as response: result=json.load(response)
    except urllib.error.HTTPError as exc:
        try: message=json.load(exc).get('error','桌面控制失败')
        except Exception: message='桌面控制失败'
        raise RuntimeError(message) from exc
    except (TimeoutError,socket.timeout) as exc: raise RuntimeError('桌面控制超时，请检查音响连接') from exc
    except (OSError,ValueError,KeyError,TypeError,urllib.error.URLError): return None
    if not isinstance(result,dict): raise RuntimeError('桌面控制返回了无法识别的结果')
    if 'error' in result: raise RuntimeError(str(result['error']))
    if 'result' not in result: raise RuntimeError('桌面控制返回了无法识别的结果')
    return result['result']
