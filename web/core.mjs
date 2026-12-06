export const STATUS = {supports:'支持',refutes:'反驳',conditional:'有条件',insufficient:'证据不足'};
export const TEMPORAL = {changed:'版本变化',unchanged_within_target:'目标范围内成立',deprecated_but_compatible:'弃用但兼容',not_a_version_change:'非版本变化',unknown:'尚不确定'};
export const MAX_INPUT=16000;
export const MAX_CLAIMS=24;
export const clone = value => JSON.parse(JSON.stringify(value));
export function familyOf(text) {
  if (/next\.?js|\bfetch\b|data cache|force-cache/i.test(text)) return 'Next.js';
  if (/python|venv|setuptools|虚拟环境/i.test(text)) return 'Python venv';
  if (/docker|compose|容器|端口映射/i.test(text)) return 'Docker Compose';
  return '待识别';
}
export function newClaim(text,index,scope='',sourceLine=null) {
  return {id:`C${String(index+1).padStart(2,'0')}`,claim:text,original_scope:'',target_scope:scope,
          family:familyOf(text),source_line:sourceLine,sample_id:null,evidence_ids:[],
          status:'insufficient',temporal_relation:'unknown',reason:'',suggestion:'',reviewed:false,
          confirmed_at:null,reference_used:false};
}
export function extractClaims(text,scope='',originalScope='') {
  if (typeof text!=='string'||text.length>MAX_INPUT) throw new Error('正文最多 16000 字，请分段核验。');
  const all=[]; let inCode=false;
  text.split(/\r?\n/).forEach((line,i)=>{
    if (/^\s*```/.test(line)) {inCode=!inCode;return;}
    if(inCode || /^\s*#{1,6}\s/.test(line)) return;
    const clean=line.replace(/^\s*(?:[-*•]|\d+[.、])\s*/, '').trim();
    if(clean.length<5) return;
    clean.split(/(?<=[。！？；])\s*/u).filter(x=>x.trim().length>=5).forEach(x=>all.push({text:x.trim(),line:i+1}));
  });
  if(!all.length) throw new Error('请粘贴至少一句可核验的陈述。代码块需配合文字说明。');
  return {claims:all.slice(0,MAX_CLAIMS).map((x,i)=>({...newClaim(x.text,i,scope,x.line),original_scope:originalScope})),total:all.length,truncated:all.length>MAX_CLAIMS};
}
export function candidateEvidence(claim,evidence) {
  return evidence.filter(e=>e.family===claim.family || claim.evidence_ids?.includes(e.id) || claim.agent_suggestion?.evidence_ids?.includes(e.id));
}
export function matchingReference(claim,cases) {
  return cases.find(c=>c.id===claim.sample_id && c.claim===claim.claim &&
    (c.original_scope||'')===(claim.original_scope||'') && c.target_scope===claim.target_scope)?.reference||null;
}
export function invalidate(claim) {
  return {...claim,reviewed:false,confirmed_at:null,reference_used:false,model_used:false};
}
export function reviewErrors(claim,evidence) {
  const errors=[];
  if(!claim.claim.trim()) errors.push('陈述不能为空。');
  if(!Object.hasOwn(STATUS,claim.status)||!Object.hasOwn(TEMPORAL,claim.temporal_relation)) errors.push('结论类型不合法。');
  const ids=new Set(evidence.map(e=>e.id));
  if(!Array.isArray(claim.evidence_ids)||claim.evidence_ids.some(id=>!ids.has(id))) errors.push('包含未知证据编号。');
  if(claim.status!=='insufficient' && !claim.evidence_ids?.length) errors.push('确认结论前，至少勾选一份实际使用的证据。');
  if(['supports','refutes'].includes(claim.status) && (!claim.target_scope.trim()||/未提供|未知|未填写|不确定|待补充/.test(claim.target_scope))) errors.push('适用版本尚未明确，请保留条件或标为证据不足。');
  if(claim.temporal_relation==='changed' && (!claim.original_scope.trim() || !evidence.some(e=>claim.evidence_ids.includes(e.id)&&/changed in version|no longer|迁移|版本变化/i.test(e.excerpt)))) errors.push('版本变化需补充原文范围，并引用明确记载变更的官方片段。');
  if(claim.reason.trim().length<4) errors.push('请填写具体的核验依据。');
  if(claim.suggestion.trim().length<4) errors.push('请填写可执行的修改建议或补充材料。');
  return errors;
}
export function makeReport(state,fixtures,now=new Date().toISOString()) {
  const used=new Set(),proposedUsed=new Set();
  const claims=state.claims.map(c=>{
    const confirmed=c.reviewed && !reviewErrors(c,fixtures.evidence).length;
    if(confirmed) c.evidence_ids.forEach(x=>used.add(x));
    c.agent_suggestion?.evidence_ids?.forEach(id=>proposedUsed.add(id));
    return {id:c.id,claim:c.claim,original_scope:c.original_scope,target_scope:c.target_scope,
            source_line:c.source_line,review_state:confirmed?'user_confirmed':'pending_review',
            status:confirmed?c.status:null,temporal_relation:confirmed?c.temporal_relation:null,
            evidence_ids:confirmed?c.evidence_ids:[],reason:confirmed?c.reason:'尚未完成复核',
            suggestion:confirmed?c.suggestion:'补充版本、阅读证据并确认结论。',
            confirmed_at:confirmed?c.confirmed_at:null,
            provenance:confirmed?(c.model_used?'user_confirmed_model_suggestion':c.reference_used?'user_confirmed_with_sample_reference':'user_review'):'local_rule_preprocessing',
            model_suggestion:c.agent_suggestion||null,
            sample_reference_id:c.sample_id||null};
  });
  return {schema_version:1,title:state.title||'未命名教程',created_at:now,mode:state.mode||'offline_replay',
          source_url:state.source_url||null,source_title:state.source_title||null,source_kind:state.source_kind||null,
          notice:state.mode==='recorded_live_run'?'这是保存的真实调用结果，当前仅离线查看，没有发起新的搜索或模型调用。运行时官方正文读取失败，采用了有日期的官方快照。模型建议仍需用户复核。':state.mode==='live_agent'?'服务端受控核验，已执行步骤以任务轨迹为准。仅通过格式与引用检查的建议可填入判断；结论仍需用户复核，不代表已复现具体项目。':'本地规则拆分与快照检索，结论由用户复核。没有为本篇教程调用实时搜索或模型；样例参考不是自动模型预测。',
          agent_run:state.agent_run||null,
          source_text:state.text,claims,evidence:fixtures.evidence.filter(e=>used.has(e.id)),
          candidate_evidence:fixtures.evidence.filter(e=>proposedUsed.has(e.id)&&!used.has(e.id)),
          counts:{total:claims.length,confirmed:claims.filter(c=>c.review_state==='user_confirmed').length,pending:claims.filter(c=>c.review_state==='pending_review').length}};
}
export function reportMarkdown(report) {
  const safe=s=>String(s??'').replaceAll('`','\\`').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('[','\\[').replaceAll(']','\\]').replaceAll('#','\\#');
  const parts=[`# 知更核验报告 · ${safe(report.title)}`,`生成时间：${report.created_at}`,report.notice,
    `共 ${report.counts.total} 条；已确认 ${report.counts.confirmed} 条；待复核 ${report.counts.pending} 条。`];
  if(report.source_url) parts.push(`知乎搜索摘要来源：${safe(report.source_title||'未命名内容')}`,`原文：${report.source_url}`,
    '当前核验材料为搜索摘要。完整教程需要打开原文后另行核对。');
  if(report.agent_run) parts.push('## 智能体执行记录',`模式：${report.mode}；任务：${report.agent_run.id}；状态：${report.agent_run.status}`,
    ...report.agent_run.trace.map(e=>`${e.stage} · ${safe(e.message)}`));
  for(const c of report.claims) parts.push(`## ${c.id} · ${c.review_state==='user_confirmed'?STATUS[c.status]:'待复核'}`,
    `陈述：${safe(c.claim)}`,`原文范围：${safe(c.original_scope||'未提供')}`,`目标范围：${safe(c.target_scope||'未提供')}`,
    `变化类型：${TEMPORAL[c.temporal_relation]||'待复核'}`,`依据：${safe(c.reason)}`,
    `建议：${safe(c.suggestion)}`,`证据：${c.evidence_ids.join('、')||'未确认'}`,`记录来源：${c.provenance}`);
  for(const c of report.claims.filter(c=>c.review_state!=='user_confirmed'&&c.model_suggestion)) parts.push(`## ${c.id} · 待复核模型建议（不是确认结论）`,
    `候选判断：${STATUS[c.model_suggestion.status]||'未知'}；${TEMPORAL[c.model_suggestion.temporal_relation]||'未知'}`,
    `候选依据：${safe(c.model_suggestion.reason)}`,`候选建议：${safe(c.model_suggestion.suggestion)}`,
    ...c.model_suggestion.quotes.map(q=>`待核对摘录 ${q.evidence_id}：${safe(q.text)}`));
  parts.push('## 引用证据');
  for(const e of report.evidence) parts.push(`### ${e.id} · ${e.title}`,`来源：${e.url}`,`适用范围：${e.scope}`,`快照时间：${e.captured_at}`,`摘录 SHA-256：${e.excerpt_sha256}`,`摘录：${safe(e.excerpt)}`);
  if(report.candidate_evidence?.length){parts.push('## 候选证据（尚未确认引用）');for(const e of report.candidate_evidence)parts.push(`### ${e.id} · ${e.title}`,`来源：${e.url}`,`适用范围：${e.scope}`,`采集时间：${e.captured_at}`,`摘录：${safe(e.excerpt)}`);}
  return parts.join('\n\n');
}
