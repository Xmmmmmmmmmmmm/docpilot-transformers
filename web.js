const q = document.querySelector('#query');
const btn = document.querySelector('#submit');
const statusNode = document.querySelector('#status');
const answerNode = document.querySelector('#answer');
const resultsNode = document.querySelector('#results');
const agentToggle = document.querySelector('#agent');
const agentPolicy = document.querySelector('#agent-policy');
agentToggle.onchange = () => {
  const enabled = agentToggle.checked;
  document.querySelector('#generate').checked = enabled;
  document.querySelector('#generate').disabled = enabled;
  document.querySelector('#rewrite').checked = false;
  document.querySelector('#rewrite').disabled = enabled;
  agentPolicy.disabled = !enabled;
  if (enabled) document.querySelector('#backend').value = 'hybrid_bilingual';
};

function el(tag, text) {
  const node = document.createElement(tag);
  node.textContent = text;
  return node;
}

function citationLinks(ids, sources) {
  const row = el('p', '');
  row.className = 'citations';
  for (const id of ids) {
    const index = sources.findIndex(source => source.id === id);
    if (index < 0) continue;
    const source = sources[index];
    const link = el('a', `[${index + 1}] ${source.title} · L${source.start}–L${source.end}`);
    link.href = '#source-' + id;
    row.append(link);
  }
  return row;
}

function renderRun(d, replayed = false) {
  answerNode.replaceChildren();
  resultsNode.replaceChildren();
  q.value = d.query;
  const inferred = d.mode.includes('_terms') ? 'hybrid_terms' : d.mode.startsWith('hybrid') ? 'hybrid' : d.mode.startsWith('vector') ? 'vector' : 'bm25';
  document.querySelector('#backend').value = d.requested_backend || inferred;
  const elapsed = typeof d.elapsed_seconds === 'number' ? `${d.elapsed_seconds}s` : '耗时未统计';
  statusNode.textContent = `${replayed ? '历史记录 · ' : ''}${d.status} · ${d.mode} · ${elapsed} · ${d.results.length} 条证据。${d.warning || ''}`;
  const process = el('article', '');
  process.append(el('h2', '检索过程'));
  if (replayed) process.append(el('p', '正在查看已保存的结果，本次查看不调用模型。'));
  process.append(el('p', `千问模型：${d.model} · 改写：${d.rewrite.status} · 该次运行千问请求数：${d.model_calls}`));
  if (d.execution_mode === 'injected_fixture') process.append(el('p', '离线假模型记录：计数为模拟轮次，实际模型API调用为0。'));
  if (d.embedding_model) process.append(el('p', '本地向量模型：' + d.embedding_model));
  process.append(el('pre', d.retrieval_query));
  if (d.usage) process.append(el('small', '该次运行接口返回用量：' + JSON.stringify(d.usage)));
  if (/^[a-f0-9]{32}$/.test(d.run_id)) {
    const link = el('a', '重新查看此结果（不调用模型）');
    link.href = '/?run=' + d.run_id;
    link.className = 'run-link';
    process.append(el('p', ''), link);
  }
  answerNode.append(process);
  if (d.agent) {
    const info = el('article', '');
    info.append(el('h2', 'Agent执行记录'));
    const counts = d.agent.counters;
    info.append(el('p', `模型请求 ${counts.model_calls}/${d.agent.limits.model_calls} · 检索 ${counts.searches}/2 · 补读 ${counts.reads}/1 · 终止：${d.agent.termination_reason}`));
    const details = el('details', '');
    details.append(el('summary', '查看工具、参数与状态轨迹'), el('pre', JSON.stringify(d.agent.events, null, 2)));
    info.append(details, el('small', '这里只展示执行事件和证据，不展示隐藏推理。'));
    if (d.validation_error) info.append(el('p', '校验项：' + d.validation_error.check));
    if (d.durable) {
      info.append(el('p', '检查点：' + d.durable.phase + ' · 可恢复：' + (d.durable.resumable ? '是' : '否')));
      if (d.durable.resumable) info.append(el('pre', 'python -m docpilot durable-resume ' + d.run_id + ' --run'));
    }
    answerNode.append(info);
  }
  if (d.evidence_ledger) {
    const info = el('article', '');
    info.append(el('h2', '证据清单'));
    info.append(el('small', '覆盖状态由模型判断；系统检查来源与摘录格式，结论支持关系仍需核对原文。'));
    const labels = {supported:'模型判断有据',partial:'部分有据',missing:'缺少依据'};
    for (const point of d.evidence_ledger.items) {
      const section = el('section', '');
      section.append(el('strong', `${point.id} · ${point.requirement}`),
        el('p', `${point.aspect} · ${labels[point.status] || point.status}`));
      for (const ref of point.evidence) {
        section.append(el('pre', ref.quote), citationLinks([ref.source_id], d.results));
      }
      if (point.gap) section.append(el('p', '待解决：' + point.gap));
      info.append(section);
    }
    answerNode.append(info);
  }
  if (d.lexical_expansion && d.lexical_expansion.matches.length) {
    const info = el('article', '');
    info.append(el('p', '本地术语扩展：' + d.lexical_expansion.matches.map(m => m.term + ' → ' + m.english).join('；')));
    info.append(el('small', '来自公开列出的领域词表，不调用模型；向量查询仍使用原问题。'));
    answerNode.append(info);
  }
  if (d.ranking) {
    const info = el('article', '');
    info.append(el('p', d.ranking.terms.length ? '按原问题英文词覆盖排序：' + d.ranking.terms.join(', ') : '原问题没有可用英文词，保留融合检索顺序。'));
    info.append(el('small', `候选 ${d.ranking.candidate_count} 条。词匹配不代表文档足以支持回答；此步骤只在本地运行。`));
    answerNode.append(info);
  }
  if (d.context_read && d.context_read.enabled) {
    const info = el('article', '');
    info.append(el('p', `实验补读：从已命中的API来源补充 ${d.context_read.added_ids.length} 条定义上下文。`));
    info.append(el('small', '补读在本地执行；资料变完整不代表回答已正确整合条件，请核对逐条引用。'));
    if (d.context_read.warnings.length) info.append(el('p', '部分补读未完成，已保留原检索结果。'));
    answerNode.append(info);
  }
  if (d.answer) {
    const article = el('article', '');
    article.append(el('h2', '中文回答'));
    if (Array.isArray(d.claims)) {
      for (const claim of d.claims) {
        const section = el('section', '');
        section.className = 'claim';
        const text = el('p', claim.text);
        text.className = 'claim-text';
        section.append(text, citationLinks(claim.citations, d.results));
        article.append(section);
      }
      if (d.limitations.length) {
        const limits = el('section', '');
        limits.className = 'limitations';
        limits.append(el('strong', '适用范围与证据缺口'));
        for (const text of d.limitations) limits.append(el('p', text));
        article.append(limits);
      }
    } else {
      article.append(el('pre', d.answer), citationLinks(d.citations, d.results));
    }
    article.append(el('small', '点击每条引用核对原文，留意结论的条件和适用范围。'));
    answerNode.append(article);
  }
  d.results.forEach((source, index) => {
    const article = el('article', '');
    article.className = 'source';
    article.id = 'source-' + source.id;
    const link = el('a', `[${index + 1}] ${source.title} / ${source.heading}`);
    link.href = source.url;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    article.append(link, el('p', `${source.version} · L${source.start}–L${source.end}`), el('pre', source.text));
    resultsNode.append(article);
  });
}

btn.onclick = async () => {
  btn.disabled = true;
  statusNode.textContent = '正在处理…';
  answerNode.replaceChildren();
  resultsNode.replaceChildren();
  try {
    const response = await fetch('/api/ask', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({query: q.value, generate: document.querySelector('#generate').checked,
        rewrite: document.querySelector('#rewrite').checked, backend: document.querySelector('#backend').value,
        agent: agentToggle.checked, agent_policy: agentPolicy.value || 'native'})
    });
    const data = await response.json();
    if (!response.ok) throw Error(data.error);
    renderRun(data);
  } catch (error) {
    statusNode.textContent = error.message;
  } finally {
    btn.disabled = false;
  }
};

const savedRun = new URLSearchParams(location.search).get('run');
if (savedRun) {
  btn.disabled = true;
  statusNode.textContent = '正在读取历史结果…';
  fetch('/api/runs/' + encodeURIComponent(savedRun)).then(async response => {
    const data = await response.json();
    if (!response.ok) throw Error(data.error);
    renderRun(data, true);
  }).catch(error => { statusNode.textContent = error.message; })
    .finally(() => { btn.disabled = false; });
}
