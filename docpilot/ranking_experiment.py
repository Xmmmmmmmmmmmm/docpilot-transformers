"""Paired development comparison on an unchanged corpus and approved cohort."""
import json
from datetime import datetime, timezone
from .corpus import ROOT, VERSION
from .review import state, evidence_metrics, write, digest, ANNOTATIONS
from .retrieval import Searcher
from .vector import VectorSearcher, HybridSearcher
from .ranking import rerank, POLICY, STOP_WORDS


def compare():
    tasks, saved = state()
    lexical = Searcher()
    vector = VectorSearcher(lexical.chunks)
    hybrid = HybridSearcher(lexical, vector)
    output = {'created_at': datetime.now(timezone.utc).isoformat(), 'identity': tasks['identity'],
              'annotations_sha256': digest(ANNOTATIONS), 'embedding': vector.meta,
              'implementation_sha256': {name: digest(ROOT/'docpilot'/name) for name in
                                         ('retrieval.py', 'vector.py', 'ranking.py', 'ranking_experiment.py')},
              'stop_words': sorted(STOP_WORDS),
              'policy': POLICY, 'api_calls': 0, 'not_heldout': True, 'not_answer_accuracy': True,
              'warning': 'Assistant-assisted development annotations; selected policy on this same cohort. No independent test claim.',
              'variants': {name: {'rows': []} for name in
                           ('bm25_glossary', 'vector', 'hybrid_rrf', 'hybrid_rrf_terms', 'hybrid_bounded_control')},
              'excluded': [], 'acceptance_unscored': []}
    for task in tasks['tasks']:
        annotation = saved['annotations'].get(task['id'])
        if not annotation or not annotation['approved'] or not annotation['answerable']:
            output['excluded'].append({'id': task['id'], 'reason': 'pending' if not annotation or not annotation['approved'] else 'unanswerable'})
            continue
        q = task['query']
        fused = hybrid.search(q, VERSION, k=40)
        ranked = rerank(fused, q, k=40)
        top = max((c['score'] for c in fused['results']), default=1)
        count = len(ranked['ranking']['terms'])
        control = sorted(ranked['results'], key=lambda c:
                         (-(.75 * c['score'] / top + .25 * len(c['matched_terms']) / count), c['base_rank'])) if count else fused['results']
        variants = {'bm25_glossary': lexical.search(q, VERSION)['results'],
                    'vector': vector.search(q, VERSION)['results'], 'hybrid_rrf': fused['results'][:5],
                    'hybrid_rrf_terms': ranked['results'][:5], 'hybrid_bounded_control': control[:5]}
        for name, items in variants.items():
            output['variants'][name]['rows'].append({'id': task['id'], 'query': q,
                **evidence_metrics(items, annotation['evidence']),
                'results': [{key: c[key] for key in ('id', 'path', 'start', 'end')} for c in items]})
    for variant in output['variants'].values():
        rows = variant['rows']
        variant.update(hits=sum(r['any_evidence_hit_at_5'] for r in rows), total=len(rows),
                       mean_evidence_recall_at_5=sum(r['evidence_recall_at_5'] for r in rows)/len(rows) if rows else None)
    baseline = {r['id']: r for r in output['variants']['hybrid_rrf']['rows']}
    output['changed_cases'] = [{'id': r['id'], 'before': baseline[r['id']]['evidence_recall_at_5'],
                                'after': r['evidence_recall_at_5']}
                               for r in output['variants']['hybrid_rrf_terms']['rows']
                               if r['evidence_recall_at_5'] != baseline[r['id']]['evidence_recall_at_5']]
    for line in (ROOT/'evaluation/user_acceptance_20261130.jsonl').read_text(encoding='utf-8').splitlines():
        if not line.strip():
            continue
        case = json.loads(line)
        q = case['query']
        fused = hybrid.search(q, VERSION, k=40)
        output['acceptance_unscored'].append({'id': case['id'], 'query': q, 'not_heldout': True,
            'keyword_baseline': lexical.search(q, VERSION)['results'],
            'hybrid_baseline': fused['results'][:5], 'hybrid_terms': rerank(fused, q)})
    write(ROOT/'runs/ranking_comparison.json', output)
    lines = ['# 英文词覆盖排序实验', '',
             '固定扩充后的293个片段和同一组17道已批准正向开发题。助手辅助标注，按此开发集选择策略；不是答案正确率或独立测试。未修改原标注。', '',
             '## 运行方法', '', '```powershell', '.\\.venv\\Scripts\\python.exe -m docpilot compare-ranking', '```', '',
             '无需联网、无需千问额度。语料、标注及向量身份与逐题结果记录在 runs/ranking_comparison.json。', '',
             '## 实际运行结果', '', '| 方式 | 至少一条证据命中@5 | 平均证据召回@5 |', '|---|---|---|']
    for name, v in output['variants'].items():
        lines.append(f"| {name} | {v['hits']}/{v['total']} | {v['mean_evidence_recall_at_5']:.4f} |")
    lines += ['', '这两个指标要求前五片段完整包含已审核证据行范围；命中一条不代表回答要点全部被覆盖。', '',
              '## 接入的策略与边界', '',
              '- 召回BM25前20、向量前20，RRF融合去重，候选最多40个。',
              '- 从用户原问题提取英文/数字/下划线词，转小写并去除固定停用词；不是语义API识别器。',
              '- 按片段正文精确匹配的不同词数降序排列，相同时保留原RRF次序；保留原分数，不解释为概率。',
              '- 仅用原问题，不使用模型改写新增的词排序；没有英文词时原顺序不变。',
              '- 不按标准答案、文件名或题号路由，不增加模型调用；网页与CLI提供可选hybrid_terms，原默认值保留。',
              '- 75%归一化RRF+25%覆盖率的对照没有带来证据命中收益，未接入。', '',
              '## 逐题变化', '']
    for c in output['changed_cases']:
        lines.append(f"- {c['id']}：证据召回 {c['before']} → {c['after']}。")
    lines += ['', '其余题在当前证据指标上未变化。仍会漏掉没有明确英文词的中文问题；词匹配也可能提升只有示例、没有定义的片段。', '',
              '用户六题仅输出候选作覆盖验收，未评分，未生成回答。它们已用于选择资料，不能作为独立测试集。', '',
              '## 下一步', '',
              '核对六题的引用和回答要求，再在明确调用预算内做生成验收，逐条检查结论与证据支持关系。检索指标不能替代这一步。', '']
    (ROOT/'docs/RANKING_EXPERIMENT.md').write_text('\n'.join(lines), encoding='utf-8')
    return {'api_calls': 0, 'not_heldout': True,
            'variants': {k: {field: value for field, value in v.items() if field != 'rows'} for k, v in output['variants'].items()},
            'changed_cases': output['changed_cases'], 'excluded': output['excluded'],
            'report': 'docs/RANKING_EXPERIMENT.md'}
