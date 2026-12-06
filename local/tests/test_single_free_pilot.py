import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from agent import Agent,AgentError,LiveProvider,free_remaining,split_claims
from serve import RunManager
from test_agent import MockProvider,FIXTURES,PAYLOAD

class SingleFreePilotTests(unittest.TestCase):
    def test_default_preserves_one_but_explicit_pilot_can_use_one(self):
        rows=[{'APIID':'zhida_openai','RemainingQuota':1}]
        with self.assertRaises(AgentError):free_remaining(rows,'zhida_openai')
        self.assertEqual(free_remaining(rows,'zhida_openai',reserve=0),1)
        for value in (0,None,True,'1'):
            with self.assertRaises(AgentError):free_remaining([{'APIID':'zhida_openai','RemainingQuota':value}],'zhida_openai',reserve=0)
        for reserve in (-1,True,2):
            with self.assertRaises(AgentError):LiveProvider('unit-test-only',free_reserve=reserve)
    def test_pilot_model_session_cap_still_applies_with_zero_reserve(self):
        provider=MockProvider(remaining=1);provider.free_reserve=0
        agent=Agent(FIXTURES,provider,fetcher=lambda *_:(_ for _ in ()).throw(OSError()))
        first=agent.run(PAYLOAD);self.assertEqual(first['status'],'awaiting_review')
        second=agent.run(PAYLOAD);self.assertEqual(second['status'],'blocked')
        self.assertEqual(sum(p=='/v1/chat/completions' for p,b in provider.requests),1)
    def test_original_scope_survives_split_and_no_budget_override_from_web(self):
        cases,_=split_claims('Next.js 的 fetch 默认缓存。','Next.js 15','Next.js 14 App Router')
        self.assertEqual(cases[0]['original_scope'],'Next.js 14 App Router')
        manager=RunManager(FIXTURES)
        with self.assertRaises(AgentError):manager.submit({**PAYLOAD,'free_reserve':0},'no-web-budget-override')
    def test_quota_queries_are_paced_without_retries(self):
        p=MockProvider();p.quota_min_interval=2
        with patch('agent.time.monotonic',side_effect=[0.0,0.0,.1,2.0]),patch('agent.time.sleep') as sleep:
            p.quotas();p.quotas()
        sleep.assert_called_once();self.assertAlmostEqual(sleep.call_args[0][0],1.9)
        self.assertEqual(len(p.requests),2)
    def test_quota_error_preserves_business_code_and_not_attempted_count(self):
        class RateLimited(MockProvider):
            def _request(self,path,body=None):
                self.requests.append((path,body))
                return {'Code':30001,'Data':None}
        p=RateLimited();r=Agent(FIXTURES,p).run(PAYLOAD)
        self.assertEqual(r['error_code'],'quota_query_failed:30001');self.assertEqual(r['business_attempts'],{})

if __name__=='__main__':unittest.main()
