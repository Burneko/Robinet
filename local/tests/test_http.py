"""Local HTTP contract tests; no external API requests."""
import http.client
import json
from pathlib import Path
import sys
import threading
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from serve import Server,RunManager

class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixtures=json.loads((Path(__file__).resolve().parents[1]/'dist'/'fixtures.json').read_text(encoding='utf-8'))
        cls.server=Server(('127.0.0.1',0),RunManager(fixtures));cls.port=cls.server.server_port
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
    @classmethod
    def tearDownClass(cls):cls.server.shutdown();cls.server.server_close();cls.thread.join()
    def request(self,method,path,body=None,headers=None):
        conn=http.client.HTTPConnection('127.0.0.1',self.port,timeout=5)
        conn.request(method,path,body=body,headers=headers or {});r=conn.getresponse();raw=r.read();status=r.status;meta=dict(r.getheaders());conn.close()
        return status,raw,meta
    def post(self,payload,extra=None):
        headers={'Content-Type':'application/json','Origin':f'http://127.0.0.1:{self.port}',
                 'X-Session-Token':self.server.session_token,'Idempotency-Key':'http-test-idempotency-000001'}
        headers.update(extra or {})
        return self.request('POST','/api/runs',json.dumps(payload),headers)
    def test_status_does_not_expose_credentials(self):
        status,raw,_=self.request('GET','/api/status');self.assertEqual(status,200)
        data=json.loads(raw);self.assertFalse(data['live_enabled']);self.assertEqual(data['free_quota_reserve'],1);self.assertEqual(data['api_version'],2)
        self.assertNotIn('secret',raw.decode().lower());self.assertNotIn('Authorization',raw.decode())
    def test_cross_origin_and_missing_session_are_blocked(self):
        for override in ({'Origin':'https://evil.example'},{'X-Session-Token':''}):
            self.assertEqual(self.post({'text':'Next.js 默认缓存。','mode':'offline_replay'},override)[0],403)
    def test_host_and_private_source_paths_blocked(self):
        self.assertEqual(self.request('GET','/api/status',headers={'Host':'evil.example'})[0],403)
        for url in ('/../agent.py','/..%2fserve.py','/api/unknown'):
            self.assertEqual(self.request('GET',url)[0],404)
    def test_static_and_api_share_no_store_and_csp(self):
        for url in ('/','/fixtures.json','/api/status'):
            status,raw,headers=self.request('GET',url);self.assertEqual(status,200)
            self.assertEqual(headers['Cache-Control'],'no-store');self.assertIn("connect-src 'self'",headers['Content-Security-Policy'])
    def test_replay_submission_is_idempotent(self):
        payload={'text':'Next.js 的 fetch 默认缓存。','target_scope':'Next.js 15','mode':'offline_replay'}
        a=self.post(payload);b=self.post(payload);self.assertEqual(a[0],202);self.assertEqual(b[0],202)
        self.assertEqual(json.loads(a[1])['id'],json.loads(b[1])['id'])
        self.assertEqual(self.post({**payload,'text':'Python 虚拟环境需要先激活。'})[0],409)
    def test_live_not_enabled_and_bad_input_do_not_launch(self):
        self.assertEqual(self.post({'text':'Next.js 默认缓存。','mode':'live_agent'},{'Idempotency-Key':'different-key-000000001'})[0],400)
        self.assertEqual(self.post({'text':'短','mode':'offline_replay'})[0],400)
        self.assertEqual(self.post({'text':'Next.js 默认缓存。','mode':'offline_replay','secret':'never-accepted'})[0],400)

if __name__=='__main__':unittest.main()
