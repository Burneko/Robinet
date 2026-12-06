import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlsplit,parse_qs
from unittest.mock import patch
from service.app import create_app,assess,FIXTURES
from local.agent import split_claims,build_plan
import json,sqlite3

class Integration(unittest.TestCase):
    def test_session_visit_login_and_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            db=Path(tmp)/'counts'
            cfg=dict(ROBINET_DB=db,ROBINET_SESSION_SECRET='x'*32,ZHIHU_OAUTH_APP_ID='example',
                     ZHIHU_OAUTH_APP_KEY='example',ZHIHU_OAUTH_REDIRECT_URI='https://localhost/auth/zhihu/callback',DEEPSEEK_API_KEY='example')
            c=create_app(cfg).test_client()
            self.assertEqual(c.get('/').status_code,200)
            def state():
                return parse_qs(urlsplit(c.get('/auth/zhihu').location).query)['state'][0]
            state()
            self.assertEqual(c.get('/auth/zhihu/callback?authorization_code=c').status_code,400)
            callback='/auth/zhihu/callback?authorization_code=c&state='+state()
            with patch('service.app.upstream',side_effect=[{'access_token':'test'},{'uid':123}]):
                self.assertEqual(c.get(callback).status_code,302)
            self.assertEqual(c.get(callback).status_code,400)
            c.get('/');c.get('/')
            with sqlite3.connect(db) as conn:
                self.assertEqual(conn.execute('SELECT sum(pv) FROM totals').fetchone()[0],3)
                self.assertEqual(conn.execute('SELECT count(*) FROM visitors').fetchone()[0],1)
            headers={'X-Robinet-CSRF':c.get('/api/session').json['csrf']}
            payload={'text':'Docker Compose 配置使用 version 字段。'}
            with patch('service.app.assess',return_value={'ok':True}):
                self.assertEqual(c.post('/api/assess',json=payload,headers=headers).status_code,200)
                self.assertEqual(c.post('/api/assess',json=payload,headers=headers).status_code,429)
            self.assertEqual(c.post('/api/logout',headers=headers).status_code,204)
            self.assertFalse(c.get('/api/session').json['user'])

    def test_assess_pipeline(self):
        claims,_=split_claims('只要包含 version 字段，现代 Docker Compose 就拒绝执行文件。','现代 Compose')
        row=dict(FIXTURES['cases'][-1]['reference'],id='C01')
        proof=next(e for e in FIXTURES['evidence'] if e['id']=='EDOCK')
        row['quotes']=[dict(evidence_id='EDOCK',text=proof['excerpt'][:48])]
        response={'choices':[{'message':{'content':json.dumps({'results':[row]})}}]}
        with patch('service.app.fetch_document',side_effect=OSError),patch('service.app.upstream',return_value=response) as call:
            result=assess(claims,build_plan(claims,'现代 Compose'),{'DEEPSEEK_API_KEY':'mock'})
            self.assertEqual(call.call_count,1)
            self.assertEqual(len(result['model_assessment']['suggestions']),1)
