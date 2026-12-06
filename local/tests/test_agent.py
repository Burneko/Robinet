"""Mock-only backend tests: no real credentials, network or model calls."""
import json
from pathlib import Path
import sys
import threading
import time
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from agent import Agent,AgentError,LiveProvider,ReplayProvider,build_plan,free_remaining,make_messages,public_url,split_claims,validate_output
from serve import RunManager

FIXTURES=json.loads((Path(__file__).resolve().parents[1]/'dist'/'fixtures.json').read_text(encoding='utf-8'))
PAYLOAD={'title':'测试教程','text':'Next.js 的 fetch 默认缓存。','target_scope':'Next.js 15 App Router','mode':'live_agent'}

class MockProvider(LiveProvider):
    def __init__(self,remaining=10,response='valid'):
        super().__init__('unit-test-only-token');self.remaining=remaining;self.response=response;self.requests=[];self.quota_min_interval=0
    def _request(self,path,body=None):
        self.requests.append((path,body))
        if path=='/api/v1/quota':return {'Code':0,'Data':[{'APIID':g,'RemainingQuota':self.remaining} for g in ('global_search','zhihu_search','zhida_openai')]}
        if '/content/' in path:return {'Code':0,'Data':{'Items':[{'Title':'官方资料','Url':'https://nextjs.org/docs/app/guides/upgrading/version-15','ContentText':'搜索摘要不是正文证据'}]}}
        if path=='/v1/chat/completions':
            if self.response=='timeout':raise AgentError('provider_transport_error')
            if self.response=='markdown':return {'choices':[{'message':{'content':'## 核验结果\n需要人工复核。'}}]}
            data=json.loads(body['messages'][1]['content'].split('待分析的数据：\n',1)[1]);source=next(e for e in data['evidence'] if e['id']=='E15')
            rows=[{'id':c['id'],'status':'refutes','temporal_relation':'not_a_version_change','evidence_ids':['E15'],
                   'quotes':[{'evidence_id':'E15','text':source['excerpt'][30:120]}],'reason':'官方文档给出了不同的默认行为。','suggestion':'核对目标版本并显式设置缓存选项。'} for c in data['cases']]
            return {'choices':[{'message':{'content':json.dumps({'results':rows},ensure_ascii=False)}}]}
        raise AssertionError('Unexpected endpoint')

class AgentTests(unittest.TestCase):
    def test_split_and_bounded_plan(self):
        claims,total=split_claims('# 标题\nNext.js 默认缓存。\n```\nfetch(url)\n```','Next.js 15')
        self.assertEqual(total,1);self.assertEqual(claims[0]['source_line'],2)
        plan=build_plan(claims,'Next.js 15');self.assertEqual(len(plan['queries']),2);self.assertEqual(plan['limits']['model_requests'],1)
        claims,total=split_claims(('这是一条足够长度的候选陈述。\n')*30,'')
        self.assertEqual(total,30);self.assertEqual(len(claims),24)
    def test_budget_unknown_duplicate_and_low_fail_closed(self):
        for rows in ([],[{'APIID':'zhida_openai','RemainingQuota':x} for x in (3,4)],*[ [{'APIID':'zhida_openai','RemainingQuota':x}] for x in (None,True,0,1,'10')]):
            with self.subTest(rows=rows),self.assertRaises(AgentError):free_remaining(rows,'zhida_openai')
        self.assertEqual(free_remaining([{'APIID':'zhida_openai','RemainingQuota':2}],'zhida_openai'),2)
    def test_insufficient_model_quota_stops_before_search(self):
        provider=MockProvider(remaining=1);r=Agent(FIXTURES,provider).run(PAYLOAD)
        self.assertEqual(r['status'],'blocked');self.assertEqual(r['business_attempts'],{})
        self.assertEqual([p for p,b in provider.requests],['/api/v1/quota'])
    def test_mock_end_to_end_with_quotes_is_pending_user_review(self):
        provider=MockProvider();seen=[]
        r=Agent(FIXTURES,provider,fetcher=lambda u,q:(_ for _ in ()).throw(OSError())).run(PAYLOAD,seen.append)
        self.assertEqual(r['status'],'awaiting_review');self.assertTrue(r['model_assessment']['structure_valid'])
        self.assertEqual(len(r['model_assessment']['suggestions']),1);self.assertEqual(r['business_attempts'],{'global_search':1,'zhihu_search':1,'zhida_openai':1})
        self.assertTrue(any(e['stage']=='review' for e in seen));self.assertNotIn('reviewed',r['claims'][0])
        messages=next(body['messages'] for path,body in provider.requests if path=='/v1/chat/completions')
        self.assertNotIn('reference_status',json.dumps(messages));self.assertNotIn('sample_reference',json.dumps(messages))
    def test_session_model_cap_stops_second_run_before_more_searches(self):
        provider=MockProvider();agent=Agent(FIXTURES,provider,lambda u,q:(_ for _ in ()).throw(OSError()))
        self.assertEqual(agent.run(PAYLOAD)['status'],'awaiting_review')
        business_before=sum('/content/' in p or p=='/v1/chat/completions' for p,b in provider.requests)
        r=agent.run(PAYLOAD);self.assertEqual(r['status'],'blocked')
        self.assertEqual(sum('/content/' in p or p=='/v1/chat/completions' for p,b in provider.requests),business_before)
    def test_markdown_and_timeout_do_not_retry(self):
        for response in ('markdown','timeout'):
            with self.subTest(response=response):
                provider=MockProvider(response=response);r=Agent(FIXTURES,provider,lambda u,q:(_ for _ in ()).throw(OSError())).run(PAYLOAD)
                self.assertEqual(sum(p=='/v1/chat/completions' for p,b in provider.requests),1)
                self.assertIn(r['status'],('needs_review','failed'))
                if response=='markdown':self.assertFalse(r['model_assessment']['structure_valid']);self.assertEqual(r['model_assessment']['suggestions'],[])
    def test_replay_never_calls_fetcher_or_live_provider(self):
        with patch('agent.build_opener',side_effect=AssertionError('network forbidden')):
            r=Agent(FIXTURES,ReplayProvider(FIXTURES),fetcher=lambda *_:self.fail('fetch forbidden')).run({**PAYLOAD,'mode':'offline_replay'})
        self.assertEqual(r['mode'],'offline_replay');self.assertEqual(r['business_attempts'],{});self.assertEqual(r['status'],'needs_review')
        self.assertEqual(r['model_raw'],FIXTURES['historical_model']['content'])
    def test_unsupported_topic_avoids_all_business_calls(self):
        provider=MockProvider();r=Agent(FIXTURES,provider).run({**PAYLOAD,'text':'这个没有在当前资料库覆盖的结论需要证据。'})
        self.assertEqual(r['error_code'],'unsupported_topic');self.assertEqual(provider.requests,[])
    def test_fabricated_quote_unknown_id_and_unknown_scope_are_rejected(self):
        claims,_=split_claims(PAYLOAD['text'],PAYLOAD['target_scope']);source=FIXTURES['evidence'][1]
        row={'id':'C01','status':'refutes','temporal_relation':'not_a_version_change','evidence_ids':[source['id']],
             'quotes':[{'evidence_id':source['id'],'text':source['excerpt'][20:100]}],'reason':'官方文档明确写出默认变化。','suggestion':'请根据目标版本重新配置。'}
        self.assertEqual(len(validate_output(json.dumps({'results':[row]}),claims,FIXTURES['evidence'])['suggestions']),1)
        for change in ({'evidence_ids':['UNKNOWN']},{'quotes':[{'evidence_id':source['id'],'text':'这是并不存在于官方文档中的伪造引文'}]},{'status':[]},{'temporal_relation':{}}):
            result=validate_output(json.dumps({'results':[{**row,**change}]}),claims,FIXTURES['evidence']);self.assertEqual(result['suggestions'],[])
        claims[0]['target_scope']='未知';self.assertEqual(validate_output(json.dumps({'results':[row]}),claims,FIXTURES['evidence'])['suggestions'],[])
        self.assertFalse(validate_output(json.dumps({'results':[row,row]}),claims,FIXTURES['evidence'])['structure_valid'])
    def test_official_fetch_allowlist_and_credential_redaction(self):
        for url in ('http://docs.python.org/3/','https://127.0.0.1/','file:///etc/passwd','https://docs.python.org.evil.example/','https://u:p@docs.python.org/','https://docs.python.org:8443/'):
            with self.assertRaises(AgentError):public_url(url)
        self.assertEqual(public_url('https://docs.python.org/3/#section'),'https://docs.python.org/3/')
        p=MockProvider();self.assertEqual(p._redact({'content':'unit-test-only-token'}),{'content':'[REDACTED]'})
        self.assertNotIn('unit-test-only-token',repr(p))
    def test_idempotency_and_conflicting_payload(self):
        manager=RunManager(FIXTURES);payload={**PAYLOAD,'mode':'offline_replay'};key='test-idempotency-key-00001'
        first=manager.submit(payload,key);self.assertEqual(manager.submit(payload,key),first)
        with self.assertRaises(AgentError):manager.submit({**payload,'text':'Python 创建一个虚拟环境。'},key)
        deadline=time.monotonic()+2
        while manager.read(first)['status']=='running' and time.monotonic()<deadline:time.sleep(.01)
        self.assertEqual(manager.read(first)['status'],'needs_review')
    def test_concurrent_new_run_is_rejected(self):
        provider=MockProvider();entered=threading.Event();release=threading.Event()
        original=provider.preflight
        def blocked(groups):entered.set();release.wait(2);return original(groups)
        provider.preflight=blocked;manager=RunManager(FIXTURES,provider,fetcher=lambda *_:(_ for _ in ()).throw(OSError()))
        manager.submit(PAYLOAD,'first-run-key-00000001');self.assertTrue(entered.wait(1))
        with self.assertRaises(AgentError) as raised:manager.submit(PAYLOAD,'second-run-key-0000002')
        self.assertEqual(raised.exception.code,'agent_busy');release.set()
        deadline=time.monotonic()+2
        while manager.busy and time.monotonic()<deadline:time.sleep(.01)
        self.assertFalse(manager.busy)

if __name__=='__main__':unittest.main()
