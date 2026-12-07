import {setupLab} from './lab.mjs';
import {STATUS,TEMPORAL,newClaim,extractClaims,matchingReference,candidateEvidence,reviewErrors,makeReport,reportMarkdown} from './core.mjs';

const byId = id => document.getElementById(id);
const escape = value => String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
const options = (labels, value) => Object.entries(labels).map(([key, name]) =>
  `<option value="${key}" ${key === value ? 'selected' : ''}>${name}</option>`).join('');
function link(url) {
  try { return /^https?:$/.test(new URL(url).protocol) ? escape(url) : '#'; }
  catch { return '#'; }
}

let fixtures, recorded, evidence, session, selectedSource;
let activeIndex = 0;
let page = 'input';
let deskPage = 'input';
let replacement;
const current = () => session.claims[activeIndex];

function show(name, focus = true) {
  if ((name === 'review' || name === 'report') && !session) return;
  page = name;
  if (name !== 'lab') deskPage = name;
  for (const key of ['input','review','report','lab']) byId(key).hidden = key !== name;
  byId('steps').hidden = name === 'lab';
  for (const el of document.querySelectorAll('[data-step]')) {
    el.disabled = el.dataset.step !== 'input' && !session;
    if (el.dataset.step === name) el.setAttribute('aria-current','step');
    else el.removeAttribute('aria-current');
  }
  for (const id of ['lab-tab','desk-tab']) {
    if ((id === 'lab-tab') === (name === 'lab')) byId(id).setAttribute('aria-current','page');
    else byId(id).removeAttribute('aria-current');
  }
  if (name === 'review') drawReview();
  if (name === 'report') drawReport();
  if (focus) { document.querySelector('#'+name+' h1').focus({preventScroll:true}); window.scrollTo(0,0); }
}

function start(next, sources = fixtures.evidence) {
  const apply = () => {
    session = next;
    selectedSource = next.source_url ? {url:next.source_url,title:next.source_title} : null;
    evidence = sources;
    activeIndex = 0;
    for (const key of ['text','target','original','title']) byId(key).value = next[key] || '';
    byId('input-error').hidden = true;
    show('review');
  };
  if (session?.claims.some(c => c.reviewed || c.edited)) {
    replacement = apply;
    byId('replace').returnValue = '';
    byId('replace').showModal();
  } else apply();
}

function sample(family) {
  const cases = fixtures.cases.filter(c => c.family === family);
  const claims = cases.map((c,i) => {
    const claim = {...newClaim(c.claim,i,c.target_scope,i*2+1),id:c.id,
      sample_id:c.id,family:c.family,original_scope:c.original_scope || ''};
    return {...claim,...structuredClone(matchingReference(claim,cases)),reference_used:true};
  });
  start({title:family+' 教程核验',target:claims[0].target_scope,original:claims[0].original_scope,
    text:claims.map(c=>c.claim).join('\n\n'),claims});
}

function loadRecord(job = recorded) {
  const {input,result} = job;
  const sources = new Map(fixtures.evidence.map(e=>[e.id,e]));
  for (const e of result.evidence) sources.set(e.id,e);
  const claims = result.claims.map((row,i) => {
    const suggestion = result.model_assessment.suggestions.find(s=>s.id===row.id);
    const claim = {...newClaim(row.claim,i,row.target_scope,row.source_line),...row,agent_suggestion:suggestion || null};
    if (suggestion) Object.assign(claim,{status:suggestion.status, temporal_relation:suggestion.temporal_relation,
      evidence_ids:[...suggestion.evidence_ids],reason:suggestion.reason,suggestion:suggestion.suggestion,model_used:true});
    return claim;
  });
  start({title:input.title,text:input.text,target:input.target_scope,original:input.original_scope,
    source_url:job.source_url,source_title:job.source_title,source_kind:job.source_kind,
    mode:job.mode,claims,agent_run:{id:job.id,status:job.status,trace:job.trace,
      recorded_at:job.recorded_at,model_response:result.model_raw,business_attempts:result.business_attempts}},[...sources.values()]);
}

function queue() {
  byId('review-context').textContent = session.title+' · '+session.claims.filter(c=>c.reviewed).length+' / '+session.claims.length+' 已确认'+(session.source_kind==='zhihu_search_excerpt'?' · 来自知乎搜索摘要':'');
  byId('claims').innerHTML = session.claims.map((c,i)=>
    `<button data-index="${i}" ${i===activeIndex?'aria-current="true"':''}><small>${escape(c.id)} · ${c.reviewed?'已确认':'待复核'}</small><span>${escape(c.claim)}</span></button>`).join('');
}

function drawReview() {
  queue();
  const c = current();
  const sources = candidateEvidence(c,evidence);
  const status = c.reviewed ? '已确认' : c.model_used ? (session.mode==='live_agent'?'DeepSeek 建议 · 待复核':'历史模型建议 · 待复核') : c.reference_used ? '样例参考 · 待复核' : '待复核';
  byId('detail').innerHTML = `<small>${escape(c.id)} · 原文第 ${escape(c.source_line)} 行</small>
    <h2 class="statement">${escape(c.claim)}</h2><p class="meta">适用环境 · ${escape(c.target_scope || '待补充')}</p>
    ${session.source_url?`<p class="meta">知乎搜索摘要 · <a href="${link(session.source_url)}" target="_blank" rel="noopener noreferrer">阅读原文</a></p>`:''}
    <section class="section"><h3>官方证据</h3>${sources.map((e,i)=>`<details class="proof" ${i===0?'open':''}><summary>${escape(e.title)}</summary>
    <blockquote>${escape(e.excerpt)}</blockquote><small>${escape(e.scope)} · 快照 ${escape(e.captured_at.slice(0,10))} · <a href="${link(e.url)}" target="_blank" rel="noopener">原文</a></small>
    <label><input type="checkbox" data-proof="${escape(e.id)}" ${c.evidence_ids.includes(e.id)?'checked':''}> 引用这份证据</label></details>`).join('') || '<p>当前主题暂无快照，可记录证据不足和待补充材料。</p>'}</section>
    <section class="decision"><h3 id="judgment-label">${status}</h3>
    <div class="pair field"><div><label for="status">判断</label><select id="status" data-field="status">${options(STATUS,c.status)}</select></div>
    <div><label for="relation">变化类型</label><select id="relation" data-field="temporal_relation">${options(TEMPORAL,c.temporal_relation)}</select></div></div>
    <div class="field"><label for="reason">核验依据</label><textarea rows="2" id="reason" maxlength="2000" data-field="reason">${escape(c.reason)}</textarea></div>
    <div class="field"><label for="suggestion">修改建议</label><textarea rows="2" id="suggestion" maxlength="2000" data-field="suggestion">${escape(c.suggestion)}</textarea></div>
    <p class="error" id="review-error" role="alert" hidden></p>
    <div class="actions"><button id="confirm" class="primary">${c.reviewed?'查看报告':'确认这条判断'}</button>${c.reviewed&&activeIndex+1<session.claims.length?'<button id="next" class="secondary">核对下一条</button>':''}</div></section>`;
}

function edit(event) {
  const field = event.target.dataset.field;
  const proof = event.target.dataset.proof;
  if (!field && !proof) return;
  const c = current();
  if (field) c[field] = event.target.value;
  if (proof) c.evidence_ids = event.target.checked ? [...new Set([...c.evidence_ids,proof])] : c.evidence_ids.filter(id=>id!==proof);
  Object.assign(c,{reviewed:false,confirmed_at:null,reference_used:false,model_used:false,edited:true});
  byId('judgment-label').textContent = '待复核';
  byId('confirm').textContent = '确认这条判断';
  byId('next')?.remove();
  byId('review-error').hidden = true;
  queue();
}

function report() { return makeReport(session,{evidence}); }
function drawReport() {
  const r = report();
  byId('report-title').textContent = r.title+(r.source_kind==='zhihu_search_excerpt'?' · 核验材料为知乎搜索摘要':'');
  byId('counts').textContent = r.counts.confirmed+' 条已确认 · '+r.counts.pending+' 条待复核';
  byId('reports').innerHTML = r.claims.map((c,i)=>
    `<article class="report-item card"><small>${escape(c.id)} · ${c.status ? STATUS[c.status]+' · 已确认':'待复核'}</small>
    <h2>${escape(c.claim)}</h2><p class="meta">${escape(c.target_scope || '目标版本待补充')}</p>
    ${c.status?`<p><strong>依据</strong>　${escape(c.reason)}</p><p><strong>建议</strong>　${escape(c.suggestion)}</p>
    ${c.evidence_ids.map(id=>{const e=evidence.find(s=>s.id===id);return `<a href="${link(e.url)}" target="_blank" rel="noopener">${escape(e.title)}</a>`;}).join(' · ')}`:''}
    <div class="actions"><button class="secondary" data-return="${i}">回到这条陈述</button></div></article>`).join('');
}

function download(format) {
  const r = report();
  const json = format === 'json';
  const blob = new Blob([json?JSON.stringify(r,null,2):reportMarkdown(r)],{type:json?'application/json':'text/markdown;charset=utf-8'});
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a'); a.href=url; a.download='知更核验报告.'+format;
  document.body.append(a); a.click(); a.remove(); setTimeout(()=>URL.revokeObjectURL(url),3000);
}

async function boot() {
  try {
    const read = async path => {const response=await fetch(path);if(!response.ok)throw Error('读取失败');return response.json();};
    [fixtures,recorded] = await Promise.all([read('./fixtures.json'),read('./validated-run.json')]);
    byId('text').addEventListener('input',()=>{selectedSource=null;});
    byId('tutorial').onsubmit = event => {
      event.preventDefault();
      const value = id => byId(id).value.trim();
      try {
        const text = value('text'), target = value('target'), original = value('original');
        const result = extractClaims(text,target,original);
        if (result.truncated) throw Error('本次超过 24 条陈述，请分段核验。');
        if (session && session.text===text && session.target===target && session.original===original && (session.source_url||null)===(selectedSource?.url||null)) {
          session.title=value('title')||'教程核验'; show('review'); return;
        }
        start({title:value('title')||'教程核验',text,target,original,claims:result.claims,
          source_url:selectedSource?.url,source_title:selectedSource?.title,
          source_kind:selectedSource?'zhihu_search_excerpt':undefined});
      } catch (err) {byId('input-error').textContent=err.message;byId('input-error').hidden=false;}
    };
    document.querySelectorAll('[data-sample]').forEach(el=>el.onclick=()=>sample(el.dataset.sample));
    document.querySelectorAll('[data-step]').forEach(el=>el.onclick=()=>show(el.dataset.step));
    byId('replace').onclose=()=>{const action=replacement;replacement=null;if(byId('replace').returnValue==='replace')action?.();};
    byId('home').onclick=()=>show('input'); byId('desk-tab').onclick=()=>show(deskPage); byId('lab-tab').onclick=()=>show('lab');
    byId('record').onclick=()=>loadRecord();
    byId('claims').onclick=e=>{const b=e.target.closest('[data-index]');if(b){activeIndex=Number(b.dataset.index);drawReview();}};
    byId('detail').oninput=edit;
    byId('detail').onclick=e=>{
      if(e.target.id==='next'){activeIndex++;show('review');return;}
      if(e.target.id!=='confirm')return;
      const c=current();
      if(c.reviewed){show('report');return;}
      const errors=reviewErrors(c,evidence);
      if(errors.length){byId('review-error').textContent=errors[0];byId('review-error').hidden=false;return;}
      c.reviewed=true;c.confirmed_at=new Date().toISOString();drawReview();byId('confirm').focus();
    };
    byId('reports').onclick=e=>{const b=e.target.closest('[data-return]');if(b){activeIndex=Number(b.dataset.return);show('review');}};
    byId('json').onclick=()=>download('json');byId('md').onclick=()=>download('md');
    byId('loading').hidden=true;show('input',false);
    await setupLab();
    if(document.querySelector('meta[name="robinet-service"]')) await setupService();
  } catch { const msg=byId('loading');msg.hidden=false;msg.textContent='数据加载失败，请刷新或重新打开完整发布包。'; }
}
boot();

async function setupService() {
  const sharecode = new URLSearchParams(location.search).get('sharecode');
  const api = path => sharecode ? `${path}?sharecode=${encodeURIComponent(sharecode)}` : path;
  const response = await fetch(api('/api/session'));
  if (!response.ok) return;
  const auth = await response.json();
  if (auth.login) {
    const account = document.createElement('button');
    account.type='button';
    account.textContent=auth.user?'退出知乎登录':'知乎登录';
    account.onclick = async () => {
      if (!auth.user) { location.assign(api('/auth/zhihu')); return; }
      account.disabled=true;
      try {
        const res=await fetch(api('/api/logout'),{method:'POST',headers:{'X-Robinet-CSRF':auth.csrf}});
        if (res.ok) location.replace(location.pathname+location.search);
        else account.disabled=false;
      } catch { account.disabled=false; }
    };
    byId('desk-tab').parentNode.append(account);
  }
  if (auth.search) {
    byId('zhihu-search').hidden = false;
    document.querySelector('#input .intro p').textContent='搜索知乎教程、选一个样例，或粘贴原文。';
    byId('search-form').onsubmit = async event => {
      event.preventDefault();
      const query = byId('search-query').value.trim();
      const submit = byId('search-submit');
      if (query.length < 2) { byId('search-status').textContent='请输入至少 2 个字的技术主题。'; return; }
      submit.disabled=true;
      byId('search-status').textContent='正在查找知乎教程…';
      try {
        const res = await fetch(api('/api/tutorials/search'),{method:'POST',headers:{'Content-Type':'application/json','X-Robinet-CSRF':auth.csrf},body:JSON.stringify({query})});
        const data = await res.json();
        if (!res.ok) throw Error(data.error || '搜索暂时不可用。');
        byId('search-status').textContent=data.results.length?`找到 ${data.results.length} 条相关内容。当前展示搜索摘要。`:'没有找到相关内容，请换一个关键词。';
        byId('search-results').innerHTML=data.results.map((item,i)=>`<article class="search-result"><h3>${escape(item.title)}</h3><small>${escape(item.author || '知乎内容')}${item.published_at?' · '+new Date(item.published_at*1000).toLocaleDateString('zh-CN'):''}</small><p>${escape(item.excerpt)}</p><div class="actions"><button type="button" class="secondary" data-use-search="${i}" ${item.excerpt.length<5?'disabled':''}>使用这段摘要</button><a href="${link(item.url)}" target="_blank" rel="noopener noreferrer">阅读原文</a></div></article>`).join('');
        byId('search-results').onclick = event => {
          const button=event.target.closest('[data-use-search]');
          if (!button) return;
          const item=data.results[Number(button.dataset.useSearch)];
          selectedSource={url:item.url,title:item.title};
          byId('text').value=item.excerpt;
          byId('target').value='';
          byId('title').value=item.title;
          byId('text').focus();
          byId('text').scrollIntoView({block:'center',behavior:'smooth'});
        };
      } catch (error) { byId('search-status').textContent=error.message; byId('search-results').replaceChildren(); }
      finally { submit.disabled=false; }
    };
  }
  if (!auth.model) return;
  const run = document.createElement('button');
  run.type='button';run.className='secondary';run.textContent='用 DeepSeek 核验';
  byId('tutorial').querySelector('.actions').prepend(run);
  run.onclick = async () => {
    const body = Object.fromEntries(['text','target','original','title'].map(k=>[k,byId(k).value.trim()]));
    if(body.text.length<5){byId('text').focus();return;}
    if(!window.confirm('将正文、适用版本及证据提交给 DeepSeek，消耗一次服务端任务预算。继续？'))return;
    run.disabled=true;run.textContent='正在取证并核验…';
    try {
      const res=await fetch(api('/api/assess'),{method:'POST',headers:{'Content-Type':'application/json','X-Robinet-CSRF':auth.csrf},body:JSON.stringify(body)});
      if(!res.ok)throw Error((await res.json().catch(()=>({}))).error || '实时请求失败，请稍后重试。');
      const result=await res.json();
      loadRecord({mode:'live_agent',id:crypto.randomUUID(),status:result.model_assessment.suggestions.length?'awaiting_review':'needs_review',trace:result.trace,result,
        source_url:selectedSource?.url,source_title:selectedSource?.title,source_kind:selectedSource?'zhihu_search_excerpt':undefined,
        input:{...body,title:body.title||'DeepSeek 教程核验',target_scope:body.target,original_scope:body.original}});
    } catch(err){byId('input-error').textContent=err.message;byId('input-error').hidden=false;}
    finally{run.disabled=false;run.textContent='用 DeepSeek 核验';}
  };
}
