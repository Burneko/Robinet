import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {extractClaims,matchingReference,newClaim,reviewErrors,makeReport,invalidate,MAX_INPUT,reportMarkdown} from '../web/core.mjs';
const fixture=JSON.parse(readFileSync(new URL('../web/fixtures.json',import.meta.url)));
const sample=id=>{const c=fixture.cases.find(x=>x.id===id);return {...newClaim(c.claim,0,c.target_scope),id:c.id,sample_id:c.id,original_scope:c.original_scope||'',family:c.family,...c.reference};};
test('sentence preprocessing retains source lines, skips code, signals truncation',()=>{
  const r=extractClaims('# 标题\nNext.js 默认缓存。需要检查目标版本。\n```js\nfetch(url)\n```\nPython 环境可单独调用。','未知');
  assert.equal(r.claims.length,3);assert.deepEqual(r.claims.map(c=>c.source_line),[2,2,6]);
  assert.ok(r.claims.every(c=>!c.reviewed&&!c.sample_id));
  const many=extractClaims(Array(30).fill('这是需要核验的一条陈述。').join('\n'));
  assert.equal(many.claims.length,24);assert.equal(many.total,30);assert.equal(many.truncated,true);
  assert.throws(()=>extractClaims('x'.repeat(MAX_INPUT+1)));assert.throws(()=>extractClaims(''));
});
test('all seven supplied references satisfy review requirements',()=>{
  for(const c of fixture.cases) assert.deepEqual(reviewErrors(sample(c.id),fixture.evidence),[],c.id);
});
test('missing version and missing evidence cannot become determinate verdicts',()=>{
  const c=sample('N03');c.status='refutes';assert.match(reviewErrors(c,fixture.evidence).join(' '),/版本/);
  const d=sample('N01');d.evidence_ids=[];assert.match(reviewErrors(d,fixture.evidence).join(' '),/证据/);
  d.evidence_ids=['NOT_REAL'];assert.match(reviewErrors(d,fixture.evidence).join(' '),/未知证据/);
});
test('a sample reference is available only for identical claim and scopes',()=>{
  const c=sample('N01');assert.ok(matchingReference(c,fixture.cases));
  c.target_scope='Next.js 99';assert.equal(matchingReference(c,fixture.cases),null);
  const copied={...sample('N01'),sample_id:null};assert.equal(matchingReference(copied,fixture.cases),null);
});
test('editing invalidates confirmation; pending labels cannot leak to export',()=>{
  const c={...sample('N01'),reviewed:true,confirmed_at:'2026-11-26T01:00:00Z',reference_used:true};
  const state={title:'测试',text:c.claim,claims:[invalidate(c),{...sample('P04'),reviewed:true}]};
  const r=makeReport(state,fixture,'fixed');assert.equal(r.claims[0].status,null);
  assert.deepEqual(r.claims[0].evidence_ids,[]);assert.equal(r.counts.confirmed,1);
  assert.equal(r.claims[1].status,'insufficient');assert.equal(r.mode,'offline_replay');
  assert.ok(reportMarkdown(r).includes('待复核'));
});
test('even a stale reviewed flag cannot bypass evidence validation',()=>{
  const c={...sample('N01'),evidence_ids:[],reviewed:true};
  const r=makeReport({text:c.claim,claims:[c]},fixture);assert.equal(r.counts.confirmed,0);assert.deepEqual(r.evidence,[]);
});
test('export includes only cited evidence and preserves snapshot provenance',()=>{
  const c={...sample('P03'),reviewed:true,confirmed_at:'2026-11-26T01:00:00Z'};
  const r=makeReport({text:c.claim,claims:[c]},fixture);assert.deepEqual(r.evidence.map(e=>e.id),['EPATH']);
  assert.match(r.evidence[0].excerpt_sha256,/^[a-f0-9]{64}$/);assert.ok(r.evidence[0].captured_at);
  assert.equal(r.claims[0].provenance,'user_review');assert.ok(reportMarkdown(r).includes('SHA-256'));
});
test('historical model response remains unstructured and separate from references',()=>{
  assert.equal(fixture.historical_model.structure_valid,false);
  assert.match(fixture.historical_model.content,/核验结论/);
  assert.ok(fixture.cases.every(c=>c.reference.provenance.includes('不是模型预测')));
  assert.ok(!JSON.stringify(fixture).includes('RemainingQuota'));
});
test('original environment propagates into locally split claims',()=>{
  const r=extractClaims('Next.js 的 fetch 默认缓存。','Next.js 15','Next.js 14 App Router');
  assert.equal(r.claims[0].original_scope,'Next.js 14 App Router');assert.equal(r.claims[0].target_scope,'Next.js 15');
});
test('a saved real run exports a separate recorded mode',()=>{
  const r=makeReport({text:'Next.js 的 fetch 默认缓存。',claims:[],mode:'recorded_live_run',agent_run:{id:'saved-real',source_mode:'live_agent',trace:[],recorded_at:'2026-11-26T13:53:12+08:00'}},fixture);
  assert.equal(r.mode,'recorded_live_run');assert.match(r.notice,/离线查看/);assert.match(r.notice,/官方正文读取失败/);assert.equal(r.agent_run.source_mode,'live_agent');
});
test('a Zhihu search excerpt keeps its source and limitation in the report',()=>{
  const claim=extractClaims('Docker Compose version 字段需要核对。','现代 Docker Compose').claims[0];
  const report=makeReport({title:'站内搜索',text:claim.claim,claims:[claim],
    source_url:'https://www.zhihu.com/question/1',source_title:'Compose 教程',
    source_kind:'zhihu_search_excerpt'},fixture);
  assert.equal(report.source_kind,'zhihu_search_excerpt');
  assert.equal(report.source_url,'https://www.zhihu.com/question/1');
  assert.match(reportMarkdown(report),/完整教程需要打开原文/);
});
