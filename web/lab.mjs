const normalize = text => text.trim().replace(/\s+/gu, " ");

export function locateQuote(excerpt, quote) {
  const needle = normalize(quote);
  if (Array.from(needle).length < 12) return -1;
  return normalize(excerpt).indexOf(needle);
}

export async function setupLab() {
  const field = name => document.getElementById('lab-' + name);
  const response = await fetch('./validated-run.json');
  if (!response.ok) throw new Error('missing_record');
  const {result} = await response.json();
  const cases = [];
  for (const item of result.model_assessment.suggestions) {
    const claim = result.claims.find(c => c.id === item.id);
    for (const quote of item.quotes) {
      const evidence = result.evidence.find(e => e.id === quote.evidence_id);
      field('case').add(new Option(item.id + ' · ' + evidence.id + ' · ' + evidence.scope, cases.length));
      cases.push({claim, evidence, quote});
    }
  }
  const selected = () => cases[field('case').selectedIndex];
  function clearResult() {
    field('excerpt').textContent = selected().evidence.excerpt;
    field('result').textContent = '可直接校验，也可改动一个词后再试。';
    delete field('result').dataset.outcome;
  }
  function reset() {
    const {claim, evidence, quote} = selected();
    field('claim').textContent = claim.claim;
    field('quote').value = quote.text;
    field('source').href = evidence.url;
    field('meta').textContent = evidence.title + ' · ' + evidence.captured_at.slice(0,10);
    clearResult();
  }
  field('case').onchange = reset;
  field('reset').onclick = reset;
  field('quote').oninput = clearResult;
  field('check').onclick = () => {
    const excerpt = normalize(selected().evidence.excerpt);
    const quote = normalize(field('quote').value);
    const start = locateQuote(excerpt, quote);
    const matched = start >= 0;
    field('result').dataset.outcome = matched ? 'pass' : 'fail';
    field('result').textContent = matched ? '逐字匹配成功。请结合版本与上下文复核陈述。' : '未匹配。引文至少需要 12 个字符，请核对大小写、标点与证据来源。';
    field('excerpt').textContent = excerpt;
    if (matched) {
      const mark = document.createElement('mark');
      mark.textContent = quote;
      field('excerpt').replaceChildren(excerpt.slice(0,start), mark, excerpt.slice(start+quote.length));
    }
  };
  reset();
}
