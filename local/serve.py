"""Loopback UI and bounded agent API; no credential is accepted from the page."""
import argparse
import getpass
import hashlib
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import threading
import warnings
from urllib.parse import urlsplit
from agent import Agent, AgentError, LIMITS, LiveProvider, ReplayProvider

ROOT=Path(__file__).resolve().parent/'dist'

class RunManager:
    def __init__(self,fixtures,live_provider=None,fetcher=None):
        self.fixtures=fixtures;self.live=live_provider;self.lock=threading.Lock()
        self.runs={};self.keys={};self.busy=False;self.fetcher=fetcher
    def submit(self,payload,key):
        if not isinstance(payload,dict) or set(payload)-{'title','text','target_scope','original_scope','mode'}:raise AgentError('invalid_payload')
        if not all(isinstance(payload.get(k,''),str) for k in ('title','text','target_scope','original_scope')):raise AgentError('invalid_payload')
        if not 5<=len(payload.get('text',''))<=16000 or len(payload.get('title',''))>100 or len(payload.get('target_scope',''))>300 or len(payload.get('original_scope',''))>500:raise AgentError('invalid_payload')
        if payload.get('mode') not in ('offline_replay','live_agent'):raise AgentError('invalid_mode')
        if not isinstance(key,str) or not 16<=len(key)<=100:raise AgentError('idempotency_key_required')
        fingerprint=hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()
        with self.lock:
            if key in self.keys:
                old_hash,run_id=self.keys[key]
                if old_hash!=fingerprint:raise AgentError('idempotency_conflict')
                return self.runs[run_id]['id']
            if self.busy:raise AgentError('agent_busy')
            if payload['mode']=='live_agent' and self.live is None:raise AgentError('live_not_enabled')
            while len(self.runs)>=20:
                old_id=next(iter(self.runs));self.runs.pop(old_id)
                self.keys={k:v for k,v in self.keys.items() if v[1]!=old_id}
            run_id=secrets.token_hex(12);self.busy=True
            self.runs[run_id]={'id':run_id,'status':'running','mode':payload['mode'],'trace':[],'result':None}
            self.keys[key]=(fingerprint,run_id)
            threading.Thread(target=self._work,args=(run_id,payload),daemon=True).start()
            return run_id
    def _work(self,run_id,payload):
        def emit(event):
            with self.lock:self.runs[run_id]['trace'].append(event)
        try:
            provider=self.live if payload['mode']=='live_agent' else ReplayProvider(self.fixtures)
            agent=Agent(self.fixtures,provider,self.fetcher) if self.fetcher is not None else Agent(self.fixtures,provider)
            result=agent.run(payload,emit)
            with self.lock:self.runs[run_id].update(status=result['status'],result=result)
        except Exception:
            with self.lock:self.runs[run_id].update(status='failed',result={'error_code':'agent_internal_error'})
        finally:
            with self.lock:self.busy=False
    def read(self,run_id):
        with self.lock:
            if run_id not in self.runs:raise AgentError('run_not_found')
            return json.loads(json.dumps(self.runs[run_id],ensure_ascii=False))

class Server(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,address,manager):
        self.manager=manager;self.session_token=secrets.token_urlsafe(32)
        super().__init__(address,Handler)

class Handler(SimpleHTTPRequestHandler):
    extensions_map={**SimpleHTTPRequestHandler.extensions_map,'.mjs':'text/javascript; charset=utf-8','.json':'application/json; charset=utf-8'}
    def __init__(self,*args,**kwargs):super().__init__(*args,directory=str(ROOT),**kwargs)
    def end_headers(self):
        self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Cache-Control','no-store')
        super().end_headers()
    def list_directory(self,path):self.send_error(404);return None
    def _local(self):
        try:u=urlsplit('http://'+self.headers.get('Host',''))
        except ValueError:return False
        return u.hostname in ('127.0.0.1','localhost') and u.netloc in ('127.0.0.1:'+str(self.server.server_port),'localhost:'+str(self.server.server_port)) and not u.username
    def _json(self,obj,status=200):
        raw=json.dumps(obj,ensure_ascii=False).encode('utf-8')
        self.send_response(status);self.send_header('Content-Type','application/json; charset=utf-8');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
    def do_HEAD(self):
        if not self._local():self.send_error(403);return
        super().do_HEAD()
    def do_GET(self):
        if not self._local():self._json({'error':'local_host_required'},403);return
        path=urlsplit(self.path).path
        try:
            if path=='/api/status':
                self._json({'api_version':2,'session_token':self.server.session_token,'live_enabled':self.server.manager.live is not None,
                            'mode':'server_agent','session_limits':LIMITS,'free_quota_reserve':1,'max_claims':24,'max_document_fetches':2});return
            if path.startswith('/api/runs/'):
                self._json(self.server.manager.read(path.removeprefix('/api/runs/')));return
            if path.startswith('/api/'):
                self._json({'error':'not_found'},404);return
            super().do_GET()
        except AgentError as exc:self._json({'error':exc.code},404)
    def do_POST(self):
        if not self._local():self._json({'error':'local_host_required'},403);return
        allowed_origin='http://'+self.headers['Host']
        if self.headers.get('Origin')!=allowed_origin or not secrets.compare_digest(self.headers.get('X-Session-Token',''),self.server.session_token):
            self._json({'error':'same_origin_session_required'},403);return
        if self.headers.get('Content-Type','').split(';')[0]!='application/json':self._json({'error':'json_required'},415);return
        try:length=int(self.headers.get('Content-Length','0'))
        except ValueError:length=0
        if not 0<length<=100000:self._json({'error':'body_size_invalid'},413);return
        self.connection.settimeout(10)
        try:
            raw=self.rfile.read(length)
            if len(raw)!=length:raise ValueError()
            payload=json.loads(raw)
        except (ValueError,OSError):self._json({'error':'invalid_json'},400);return
        try:
            if urlsplit(self.path).path!='/api/runs':self._json({'error':'not_found'},404);return
            run_id=self.server.manager.submit(payload,self.headers.get('Idempotency-Key'))
            self._json({'id':run_id},202)
        except AgentError as exc:
            self._json({'error':exc.code},409 if exc.code in ('agent_busy','idempotency_conflict') else 400)
    def log_message(self,format,*args):pass

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,default=8765);parser.add_argument('--live',action='store_true')
    args=parser.parse_args();provider=None
    if args.live:
        warnings.simplefilter('error',getpass.GetPassWarning)
        try:secret=os.environ.get('ZHIHU_ACCESS_SECRET') or getpass.getpass('Access Secret (hidden, memory only): ').strip()
        except getpass.GetPassWarning:raise SystemExit('Secure terminal unavailable; live mode not started.')
        if not secret or len(secret)>1024 or any(c.isspace() for c in secret):raise SystemExit('Invalid credential input.')
        provider=LiveProvider(secret);secret=None
    fixtures=json.loads((ROOT/'fixtures.json').read_text(encoding='utf-8'))
    server=Server(('127.0.0.1',args.port),RunManager(fixtures,provider))
    print(f'知更本地工作台：http://127.0.0.1:{server.server_port}',flush=True)
    print('实时核验可用；每次调用前检查免费额度。' if provider else '离线演练模式；不调用外部接口。',flush=True)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()

if __name__=='__main__':main()
