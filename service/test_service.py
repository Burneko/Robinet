import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from local.agent import build_plan, split_claims
from service.app import FIXTURES, assess, create_app, zhihu_tutorials


class Integration(unittest.TestCase):
    def test_anonymous_search_cache_budget_and_visits(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / 'counts.sqlite3'
            app = create_app(dict(ROBINET_DB=db, ROBINET_SESSION_SECRET='x' * 32,
                                  ZHIHU_ACCESS_SECRET='test-secret', DEEPSEEK_API_KEY='test-key',
                                  ROBINET_DAILY_SEARCHES=1, ROBINET_DAILY_CALLS=1))
            client = app.test_client()
            self.assertEqual(client.get('/').status_code, 200)
            self.assertEqual(client.get('/auth/zhihu').status_code, 404)
            session = client.get('/api/session').json
            self.assertTrue(session['search'])
            self.assertTrue(session['model'])
            search = {'query': 'Docker Compose 教程'}
            self.assertEqual(client.post('/api/tutorials/search', json=search).status_code, 403)
            headers = {'X-Robinet-CSRF': session['csrf']}
            example = [{'title': '教程', 'url': 'https://www.zhihu.com/question/1', 'excerpt': 'Docker Compose 的配置方式。'}]
            with patch('service.app.zhihu_tutorials', return_value=example) as provider:
                first = client.post('/api/tutorials/search', json=search, headers=headers)
                self.assertEqual(first.status_code, 200)
                self.assertFalse(first.json['cached'])
                second = client.post('/api/tutorials/search', json=search, headers=headers)
                self.assertEqual(second.status_code, 200)
                self.assertTrue(second.json['cached'])
                self.assertEqual(provider.call_count, 1)
            self.assertEqual(client.post('/api/tutorials/search', json={'query': 'Next.js 教程'}, headers=headers).status_code, 429)
            with patch('service.app.assess', return_value={'ok': True}):
                claim = {'text': 'Docker Compose 配置使用 version 字段。'}
                self.assertEqual(client.post('/api/assess', json=claim, headers=headers).status_code, 200)
                self.assertEqual(client.post('/api/assess', json=claim, headers=headers).status_code, 429)
            client.get('/')
            with sqlite3.connect(db) as conn:
                self.assertEqual(conn.execute('SELECT pv, searches, calls FROM totals').fetchone(), (2, 1, 1))
                self.assertEqual(conn.execute('SELECT count(*) FROM visitors').fetchone()[0], 1)

    def test_search_result_attribution_and_host_filter(self):
        response = {'Code': 0, 'Data': {'Items': [
            {'Title': '教程', 'ContentText': '教程摘要', 'Url': 'https://www.zhihu.com/question/1', 'AuthorName': '作者', 'EditTime': 1760000000},
            {'Title': '伪造', 'ContentText': '不可用', 'Url': 'https://zhihu.com.evil.example/question/1'},
        ]}}
        with patch('service.app.LiveProvider') as provider:
            provider.return_value._business.return_value = response
            found = zhihu_tutorials('Docker Compose', 'test-secret')
            self.assertEqual(len(found), 1)
            self.assertEqual(found[0]['author'], '作者')
            self.assertEqual(found[0]['url'], 'https://www.zhihu.com/question/1')
            self.assertIn('Query=Docker+Compose', provider.return_value._business.call_args.args[1])

    def test_assess_pipeline(self):
        claims, _ = split_claims('只要包含 version 字段，现代 Docker Compose 就拒绝执行文件。', '现代 Compose')
        row = dict(FIXTURES['cases'][-1]['reference'], id='C01')
        proof = next(e for e in FIXTURES['evidence'] if e['id'] == 'EDOCK')
        row['quotes'] = [dict(evidence_id='EDOCK', text=proof['excerpt'][:48])]
        response = {'choices': [{'message': {'content': json.dumps({'results': [row]})}}]}
        with patch('service.app.fetch_document', side_effect=OSError), patch('service.app.upstream', return_value=response) as call:
            result = assess(claims, build_plan(claims, '现代 Compose'), {'DEEPSEEK_API_KEY': 'mock'})
            self.assertEqual(call.call_count, 1)
            self.assertEqual(len(result['model_assessment']['suggestions']), 1)
