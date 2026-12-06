import {STATUS,TEMPORAL,clone,newClaim,extractClaims,candidateEvidence,matchingReference,invalidate,reviewErrors,makeReport,reportMarkdown,familyOf} from './core.mjs';
const $=s=>document.querySelector(s);
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function safeUrl(raw){try{const u=new URL(raw);return ['https:','http:'].includes(u.protocol)?u.href:'#';}catch{return '#';}}
let fixtures,state={title:'',text:'',target:'',claims:[],active:0},view='workspace',toastTimer,pendingReplacement;
let serverStatus=null,agentBusy=false,baseEvidence=[],pendingSubmission=null;
const active=()=>state.claims[state.active];
function toast(text){clearTimeout(toastTimer);$('#toast').textContent=text;$('#toast').hidden=false;toastTimer=setTimeout(()=>$('#toast').hidden=true,6500);}
function setView(name){
  view=name;
  for(const id of ['workspace','report','history']) $('#'+id).hidden=id!==name;
  document.querySelectorAll('[data-view]').forEach(el=>el.classList.toggle('active',el.dataset.view===name));
  $('#page-name').textContent={workspace:'教程核验',report:'本次报告',history:'实测记录'}[name];
  if(name==='report') renderReport();
  window.scrollTo({top:0,behavior:'smooth'});
}
function replaceWork(action){
  if(state.claims.length && (state.claims.some(c=>c.reviewed)||state.text!==$('#text').value)){
    pendingReplacement=action;$('#replace-dialog').showModal();
  }else action();
}
function setInputs(){for(const key of ['title','target','text','original']) $('#'+key).value=state[key]||'';updateCount();}
function updateCount(){$('#char-count').textContent=`${$('#text').value.length} / 16000`;$('#source-dirty').hidden=!state.claims.length || ($('#text').value===state.text && $('#target').value===state.target && $('#original').value===(state.original||''));}
function loadDemo(family,notify=true){
  fixtures.evidence=clone(baseEvidence);$('#agent-run').hidden=true;updateModeBadge('offline_replay');
  const selected=fixtures.cases.filter(c=>c.family===family);
  state={title:{'Next.js':'Next.js 14 教程迁移到 15','Python venv':'Python 虚拟环境的版本与使用条件','Docker Compose':'Compose version 字段兼容性'}[family],
    target:{'Next.js':'Next.js 15 · App Router','Python venv':'CPython 3.12 · 默认 venv','Docker Compose':'现代 Docker Compose Specification'}[family],
    text:selected.map(c=>c.claim).join('\n\n'),original:selected[0]?.original_scope||'',active:0,
    claims:selected.map((c,i)=>({...newClaim(c.claim,i,c.target_scope,i*2+1),id:c.id,original_scope:c.original_scope||'',family:c.family,sample_id:c.id}))};
  setInputs();renderWorkspace();
  if(notify) toast('已载入取证样例。参考标签需要逐条阅读并确认。');
}
function renderList(){
  const count=state.claims.length,confirmed=state.claims.filter(c=>c.reviewed).length;
  $('#claim-count').textContent=count;$('#report-count').textContent=confirmed;
  $('#review-progress').textContent=count?`${confirmed} / ${count} 已确认`:'尚未开始';
  $('#claim-empty').hidden=!!count;$('#claim-list').hidden=!count;
  $('#claim-list').innerHTML=state.claims.map((c,i)=>`<button class="claim-card ${state.active===i?'active':''}" data-claim-index="${i}" aria-pressed="${state.active===i}"><div class="claim-card-top"><span>${esc(c.id)}</span><span class="tag ${c.reviewed?esc(c.status):'pending'}">${c.reviewed?STATUS[c.status]:'待复核'}</span></div><p>${esc(c.claim)}</p><div class="claim-meta"><span>${esc(c.family)}</span><span>${c.sample_id?'取证样例':'本地规则拆分'}${c.source_line?` · 原文第 ${c.source_line} 行`:''}</span></div></button>`).join('');
}
function renderWorkspace(){renderList();renderDetail();}
function options(map,value){return Object.entries(map).map(([key,label])=>`<option value="${key}" ${key===value?'selected':''}>${label}</option>`).join('');}
function evidenceHtml(e,c){return `<article class="evidence-card"><div class="evidence-title"><input type="checkbox" id="ev-${e.id}" data-evidence="${e.id}" ${c.evidence_ids.includes(e.id)?'checked':''}><label for="ev-${e.id}"><strong>${esc(e.id)}</strong> · ${esc(e.title)}</label><a href="${esc(safeUrl(e.url))}" target="_blank" rel="noopener noreferrer">原文</a></div><div class="evidence-scope">${esc(e.scope)}</div><details><summary>阅读官方摘录</summary><blockquote lang="en">${esc(e.excerpt)}</blockquote><p class="evidence-date">官方文档快照 · ${esc(e.captured_at.slice(0,10))}<br>摘录校验：${esc(e.excerpt_sha256.slice(0,16))}…</p></details></article>`;}
function renderDetail(){
  const c=active();$('#detail-empty').hidden=!!c;$('#detail').hidden=!c;$('#detail-id').textContent=c?.id||'未选择';
  if(!c) return;
  const evidence=candidateEvidence(c,fixtures.evidence),ref=matchingReference(c,fixtures.cases);
  $('#detail').innerHTML=`<div class="detail-top"><div class="detail-label"><span class="field-label">待核验陈述</span><span class="muted label">${esc(c.family)}</span></div><textarea class="edit-text" data-field="claim" maxlength="2000" aria-label="编辑待核验陈述">${esc(c.claim)}</textarea><div class="scope-grid"><div><label class="field-label" for="original-scope">原文范围</label><textarea id="original-scope" data-field="original_scope" maxlength="500" placeholder="原文版本和前提">${esc(c.original_scope)}</textarea></div><div><label class="field-label" for="target-scope">目标范围</label><textarea id="target-scope" data-field="target_scope" maxlength="500" placeholder="实际要使用的版本">${esc(c.target_scope)}</textarea></div></div>${c.agent_suggestion?'<button id="use-model-suggestion" class="model-button">填入已通过引用检查的模型建议（仍需确认）</button>':''}</div>
    <div class="detail-evidence"><div class="section-heading">官方证据 <span class="count">${evidence.length}</span></div><div class="hint">按主题筛选的候选快照。阅读适用范围后，勾选实际用于判断的证据。</div>${evidence.length?evidence.map(e=>evidenceHtml(e,c)).join(''):'<div class="notice">当前快照库没有该主题的证据。请保留为证据不足，后续再补充检索。</div>'}</div>
    <div class="detail-judgment"><div class="section-heading">记录你的判断</div><div class="judgment-grid"><div><label class="field-label" for="status">证据判断</label><select id="status" data-field="status">${options(STATUS,c.status)}</select></div><div><label class="field-label" for="temporal">变化类型</label><select id="temporal" data-field="temporal_relation">${options(TEMPORAL,c.temporal_relation)}</select></div></div><label class="field-label" for="reason">核验依据</label><textarea id="reason" class="review-text" data-field="reason" maxlength="2000" placeholder="证据说明了什么？有哪些不能确定的条件？">${esc(c.reason)}</textarea><label class="field-label" for="suggestion">修改建议 / 待补充材料</label><textarea id="suggestion" class="review-text" data-field="suggestion" maxlength="2000" placeholder="例如：补充版本，或显式配置缓存。">${esc(c.suggestion)}</textarea>${ref?'<button id="use-reference" class="ref-button">填入样例复核参考（仍需确认）</button><p class="hint">人工辅助参考，未经独立双人复核；不是模型预测。编辑陈述或范围后参考失效。</p>':''}<div class="confirm-row"><div id="reviewed-message" class="reviewed-message" ${c.reviewed?'':'hidden'}>已确认 · 后续编辑将重新进入待复核</div><button id="confirm-review" class="button primary full">${c.reviewed?'更新确认记录':'确认本条核验'}</button></div></div>`;
}
function markDirty(){
  const c=active();if(!c) return;
  state.claims[state.active]=invalidate(c);renderList();
  const m=$('#reviewed-message');if(m)m.hidden=true;
  const confirm=$('#confirm-review');if(confirm)confirm.textContent='确认本条核验';
}
function renderReport(){
  const r=makeReport(state,fixtures);
  $('#report-summary').textContent=`共 ${r.counts.total} 条陈述 · ${r.counts.confirmed} 条已确认 · ${r.counts.pending} 条待复核`;
  $('#download-json').disabled=!r.counts.total;$('#download-md').disabled=!r.counts.total;
  $('#report-body').innerHTML=`<div class="notice report-notice">${esc(r.notice)}<br>来源：${esc(r.title)}。草稿只在本机保留；刷新会清除当前页面，请及时导出。</div>`+(r.claims.length?r.claims.map(c=>`<article class="report-item"><h2>${esc(c.id)} <span class="tag ${c.status||'pending'}">${c.status?STATUS[c.status]:'待复核'}</span><span class="muted label">${TEMPORAL[c.temporal_relation]||'尚未确认'}</span></h2><h3>${esc(c.claim)}</h3><p class="scope-line">原文：${esc(c.original_scope||'未提供')}<br>目标：${esc(c.target_scope||'未提供')}</p><p><strong>依据</strong>　${esc(c.reason)}<br><strong>建议</strong>　${esc(c.suggestion)}</p><div class="report-evidence">${c.evidence_ids.length?'已引用官方材料':'尚未确认引用'}${c.evidence_ids.map(id=>{const e=r.evidence.find(e=>e.id===id);return `<a href="${esc(safeUrl(e.url))}" target="_blank" rel="noopener noreferrer">${id} · ${esc(e.title)}</a>`;}).join('')}<p>${c.provenance==='user_confirmed_model_suggestion'?'用户确认模型建议':c.provenance==='user_confirmed_with_sample_reference'?'用户按样例参考确认':c.provenance==='user_review'?'用户复核记录':'本地规则预处理 · 未形成核验结论'}</p></div></article>`).join(''):'<div class="empty"><h3>尚无待核验陈述</h3><p>返回工作台，粘贴正文或载入样例。</p></div>');
}
function renderHistory(){
  $('#model-meta').textContent=`${fixtures.historical_model.model} · 2026-11-26 · 7 条陈述，1 次调用`;
  $('#model-raw').textContent=fixtures.historical_model.content;
  $('#search-history').innerHTML=fixtures.searches.map(g=>`<div class="search-group"><h3>${g.kind==='zhihu_search'?'知乎搜索':'全网搜索'} · ${g.items.length} 条结果</h3><p>查询：${esc(g.query)}</p>${g.items.map(r=>`<div class="search-result"><a href="${esc(safeUrl(r.Url))}" target="_blank" rel="noopener noreferrer">${esc(r.Title)}</a><details><summary>查看当时返回的摘要</summary><p class="search-content">${esc(r.ContentText)}</p></details></div>`).join('')}</div>`).join('');
}
function download(type){
  const report=makeReport(state,fixtures),content=type==='json'?JSON.stringify(report,null,2):reportMarkdown(report);
  const blob=new Blob([content],{type:type==='json'?'application/json;charset=utf-8':'text/markdown;charset=utf-8'});
  const link=document.createElement('a'),url=URL.createObjectURL(blob);link.href=url;link.download=`知更核验报告-${new Date().toISOString().slice(0,10)}.${type==='json'?'json':'md'}`;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);toast('已导出报告，待复核项不会被写成已确认结论。');
}
function attach(){
  document.querySelectorAll('[data-view]').forEach(b=>b.addEventListener('click',()=>setView(b.dataset.view)));
  $('#show-report').addEventListener('click',()=>setView('report'));$('#back-work').addEventListener('click',()=>setView('workspace'));
  document.querySelectorAll('[data-demo]').forEach(b=>b.addEventListener('click',()=>replaceWork(()=>loadDemo(b.dataset.demo))));
  $('#title').addEventListener('input',()=>state.title=$('#title').value);
  $('#text').addEventListener('input',updateCount);
  $('#target').addEventListener('input',updateCount);
  $('#original').addEventListener('input',updateCount);
  $('#run-replay').addEventListener('click',()=>replaceWork(()=>runAgent('offline_replay')));
  $('#run-live').addEventListener('click',()=>replaceWork(()=>runAgent('live_agent')));
  $('#load-validated-run').addEventListener('click',()=>replaceWork(loadValidatedRun));
  $('#extract').addEventListener('click',()=>{
    try{
      const result=extractClaims($('#text').value,$('#target').value,$('#original').value),text=$('#text').value,target=$('#target').value,title=$('#title').value,original=$('#original').value;
      replaceWork(()=>{state={title,text,target,original,claims:result.claims,active:0};fixtures.evidence=clone(baseEvidence);$('#agent-run').hidden=true;updateModeBadge('offline_replay');updateCount();renderWorkspace();toast(result.truncated?`共拆分 ${result.total} 条，本次保留前 24 条。请将剩余正文分批核验。`:`拆分出 ${result.total} 条待核验陈述，请逐条检查版本与证据。`);});
    }catch(e){toast(e.message);}
  });
  $('#claim-list').addEventListener('click',e=>{const b=e.target.closest('[data-claim-index]');if(b){state.active=Number(b.dataset.claimIndex);renderWorkspace();}});
  $('#detail').addEventListener('input',e=>{
    const el=e.target,c=active();if(!c)return;
    if(el.dataset.field){c[el.dataset.field]=el.value;markDirty();if(el.dataset.field==='claim'){
      const updated=active(),family=familyOf(el.value);
      if(family!==updated.family){updated.family=family;updated.evidence_ids=[];}
    }
    if(['claim','original_scope','target_scope'].includes(el.dataset.field)){active().agent_suggestion=null;$('#use-model-suggestion')?.remove();}
    if(!matchingReference(active(),fixtures.cases))$('#use-reference')?.remove();}
  });
  $('#detail').addEventListener('change',e=>{
    const el=e.target,c=active();if(!c)return;
    if(el.dataset.evidence){c.evidence_ids=el.checked?[...new Set([...c.evidence_ids,el.dataset.evidence])]:c.evidence_ids.filter(id=>id!==el.dataset.evidence);markDirty();}
    if(el.dataset.field==='claim')renderWorkspace();
  });
  $('#detail').addEventListener('click',e=>{
    if(e.target.closest('#use-model-suggestion')){
      const c=active(),suggestion=c.agent_suggestion;if(!suggestion)return;
      Object.assign(c,{status:suggestion.status,temporal_relation:suggestion.temporal_relation,evidence_ids:[...suggestion.evidence_ids],reason:suggestion.reason,suggestion:suggestion.suggestion,reviewed:false,confirmed_at:null,model_used:true,reference_used:false});renderWorkspace();toast('已填入模型建议。请检查适用版本与证据后确认。');
    }
    if(e.target.closest('#use-reference')){
      const c=active(),ref=matchingReference(c,fixtures.cases);if(!ref)return;
      Object.assign(c,clone(ref),{reviewed:false,confirmed_at:null,reference_used:true});renderWorkspace();toast('已填入人工辅助参考。请阅读证据后点击确认。');
    }
    if(e.target.closest('#confirm-review')){
      const c=active(),errors=reviewErrors(c,fixtures.evidence);if(errors.length){toast(errors[0]);return;}
      c.reviewed=true;c.confirmed_at=new Date().toISOString();renderWorkspace();toast(`已确认 ${c.id}，报告保留证据引用与确认来源。`);
    }
  });
  $('#download-json').addEventListener('click',()=>download('json'));$('#download-md').addEventListener('click',()=>download('md'));
  $('#replace-cancel').addEventListener('click',()=>{$('#replace-dialog').close();pendingReplacement=null;});
  $('#replace-confirm').addEventListener('click',()=>{$('#replace-dialog').close();const action=pendingReplacement;pendingReplacement=null;action?.();});
  $('#replace-dialog').addEventListener('cancel',()=>pendingReplacement=null);
  window.addEventListener('beforeunload',e=>{if(state.claims.some(c=>c.reviewed)){e.preventDefault();e.returnValue='';}});
}
function updateModeBadge(mode){$('.mode-badge').innerHTML=`<span></span> ${mode==='recorded_live_run'?'真实运行记录 · 离线查看':mode==='live_agent'?'实时智能体 · 结论待复核':'离线模式 · 不调用外部 API'}`;}
function agentError(code){
  if(code==='quota_query_failed:30001')return '平台限制了额度查询频率，本次已停止，未自动重试。稍后可重新提交任务。';
  if(code?.startsWith('quota_query_failed:'))return '免费额度查询未成功，任务已停止；未继续调用搜索或模型。';
  if(code?.startsWith('free_quota_insufficient:'))return '免费额度不足：实时核验已在预算检查处停止，并保留最后 1 次免费额度。';
  if(code?.startsWith('session_limit:'))return '已达到本次服务启动的调用上限，任务停止，不自动重试。';
  return {live_not_enabled:'实时模式尚未启用，请使用实时启动脚本。',agent_busy:'已有任务正在执行，请等待完成。',unsupported_topic:'当前只覆盖 Next.js、Python venv、Docker Compose，其他主题需补充证据。',provider_transport_error:'上游请求失败。没有自动重试；已发出的调用可能计入额度。',no_official_evidence:'未找到官方证据，保留为待复核。',invalid_text:'请粘贴 5 至 16000 字的待核验正文。',invalid_payload:'输入不符合要求，请检查字数和版本范围。'}[code]||'任务未能完成。可查看轨迹和返回内容，不会自动重试模型。';
}
async function connectAgent(){
  try{const r=await fetch('/api/status',{cache:'no-store'});if(!r.ok)throw new Error();serverStatus=await r.json();
    if(serverStatus.api_version!==2){serverStatus=null;$('#agent-capability').textContent='本地服务需要重启以加载更新。已保存的真实测试实例仍可离线查看。';return;}
    $('#run-replay').disabled=false;$('#run-live').disabled=!serverStatus.live_enabled;
    $('#agent-capability').textContent=serverStatus.live_enabled?'实时模式可用。每次最多 2 次搜索和 1 次模型核验，保留最后 1 次免费额度。':'离线演练可用，不消耗额度。实时核验尚未启用。';
  }catch{$('#agent-capability').textContent='当前是静态预览。用本地启动脚本运行后，可使用服务端智能体。';}
}
function showTrace(job){
  const labels={extract:'拆解',plan:'计划',budget:'预算',search:'检索',evidence:'取证',model:'模型',validate:'校验',review:'复核',stop:'停止'};
  $('#agent-run').hidden=false;$('#agent-run-id').textContent=`任务 ${job.id}`;
  $('#agent-run-status').textContent=job.mode==='recorded_live_run'?'历史真实核验 · 等待复核':({running:'正在执行核验',awaiting_review:'已取得模型建议 · 等待复核',needs_review:'需要补充或人工复核',blocked:'额度检查阻止了调用',failed:'本次运行停止'}[job.status]||job.status);
  $('#agent-trace').innerHTML=(job.trace||[]).map(e=>`<li class="trace-${esc(e.state)}"><b>${labels[e.stage]||esc(e.stage)}</b><span>${esc(e.message)}</span></li>`).join('');
}
function setAgentBusy(busy){
  agentBusy=busy;$('#run-replay').disabled=busy||!serverStatus;$('#run-live').disabled=busy||!serverStatus?.live_enabled;
  document.querySelectorAll('#extract,#text,#title,#target,#original,#load-validated-run,[data-demo],#detail input,#detail textarea,#detail select,#detail button').forEach(el=>el.disabled=busy);
}
function applyAgentResult(job,payload){
  const r=job.result||{};if(!Array.isArray(r.claims))return;
  const suggestions=r.model_assessment?.suggestions||[];
  const evidence=new Map(baseEvidence.map(e=>[e.id,clone(e)]));for(const e of r.evidence||[])evidence.set(e.id,e);fixtures.evidence=[...evidence.values()];
  state={title:payload.title,text:payload.text,target:payload.target_scope,original:payload.original_scope||'',active:0,mode:job.mode,
    agent_run:{id:job.id,status:job.status,trace:job.trace,business_attempts:r.business_attempts||{},elapsed_seconds:r.elapsed_seconds,model_response:r.model_raw||'',model_issues:r.model_assessment?.issues||[],error_code:r.error_code||null,source_mode:job.source_mode||job.mode,recorded_at:job.recorded_at||null},
    claims:r.claims.map((c,i)=>({...newClaim(c.claim,i,c.target_scope,c.source_line),...c,sample_id:null,agent_suggestion:suggestions.find(s=>s.id===c.id)||null}))};
  setInputs();renderWorkspace();updateModeBadge(job.mode);
  if(r.model_raw){$('#agent-output').hidden=false;$('#agent-output-raw').textContent=r.model_raw;
    $('#agent-output-note').textContent=job.mode==='recorded_live_run'?'已保存的真实模型返回。此时仅离线查看，不是本次实时分析。':job.mode==='offline_replay'?'历史模型响应，非本次正文的实时分析。只演示异常输出如何进入待复核。':'本次模型原始响应。通过格式和引用检查的建议仍需确认。';
    $('#agent-output-issues').textContent=JSON.stringify(r.model_assessment?.issues||[],null,2);}
  if(r.error_code)toast(agentError(r.error_code));else toast(job.status==='awaiting_review'?'核验建议已生成，请逐条复核。':'流程已完成，结果保留为待复核；没有自动修复重试。');
}
async function loadValidatedRun(){
  try{const response=await fetch('./validated-run.json',{cache:'no-store'});if(!response.ok)throw new Error();const job=await response.json();
    applyAgentResult(job,{...job.input,mode:'recorded_live_run'});showTrace(job);$('#agent-run-id').textContent=`历史任务 · ${job.recorded_at.slice(0,16).replace('T',' ')}（北京时间）`;
    $('#agent-capability').textContent=job.notice;toast('已载入真实核验记录，没有发起新的模型调用。');
  }catch{toast('真实运行记录加载失败，请检查启动目录或刷新页面。');}
}
async function runAgent(mode){
  if(agentBusy||!serverStatus)return;
  const payload={title:$('#title').value,text:$('#text').value,target_scope:$('#target').value,original_scope:$('#original').value,mode};
  if(payload.text.length<5){toast('请先粘贴待核验正文。');return;}
  const fingerprint=JSON.stringify(payload);
  if(!pendingSubmission||pendingSubmission.fingerprint!==fingerprint)pendingSubmission={fingerprint,key:crypto.randomUUID(),id:null};
  setAgentBusy(true);$('#agent-output').hidden=true;$('#agent-run').hidden=false;$('#agent-run-status').textContent='正在提交本机任务…';$('#agent-trace').innerHTML='';
  try{
    if(!pendingSubmission.id){
      const response=await fetch('/api/runs',{method:'POST',headers:{'Content-Type':'application/json','X-Session-Token':serverStatus.session_token,'Idempotency-Key':pendingSubmission.key},body:JSON.stringify(payload)});
      const data=await response.json();if(!response.ok)throw new Error(data.error);pendingSubmission.id=data.id;
    }
    const deadline=Date.now()+240000;
    while(Date.now()<deadline){
      const response=await fetch('/api/runs/'+encodeURIComponent(pendingSubmission.id),{cache:'no-store'});if(!response.ok)throw new Error('poll_failed');
      const job=await response.json();showTrace(job);
      if(job.status!=='running'){applyAgentResult(job,payload);pendingSubmission=null;return;}
      await new Promise(resolve=>setTimeout(resolve,500));
    }
    toast('任务仍在后台运行。再次点击同一模式会继续读取原任务，不重复发起调用。');
  }catch(e){$('#agent-run-status').textContent=agentError(e.message);toast(agentError(e.message));}
  finally{setAgentBusy(false);}
}
async function boot(){
  try{const res=await fetch('./fixtures.json',{cache:'no-store'});if(!res.ok)throw new Error('fixture_load_failed');fixtures=await res.json();
    baseEvidence=clone(fixtures.evidence);attach();renderHistory();loadDemo('Next.js',false);$('#loading').hidden=true;setView('workspace');connectAgent();
  }catch(e){$('#loading').textContent='本地证据加载失败。请通过启动脚本打开网页，直接双击 HTML 无法载入数据。';console.error(e);}
}
boot();
