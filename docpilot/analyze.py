"""Reproducible local development analysis; no LLM API calls."""
import json
from .corpus import ROOT, VERSION
from .review import state, score, evidence_metrics, write
from .retrieval import Searcher, GLOSSARY
from .vector import VectorSearcher


def diverse(items, k=5):
    selected, deferred, counts = [], [], {}
    for item in items:
        path = item['path']
        if counts.get(path, 0) < 2:
            selected.append(item)
            counts[path] = counts.get(path, 0) + 1
        else:
            deferred.append(item)
    return (selected + deferred)[:k]


def analyze():
    tasks, saved = state()
    approved = score()
    lexical = Searcher()
    vector = VectorSearcher(lexical.chunks)
    output = {'split': 'assistant_annotated_development', 'api_calls': 0,
              'identity': tasks['identity'], 'embedding': vector.meta,
              'not_answer_accuracy': True, 'not_heldout': True,
              'approved_metrics': approved, 'experiments': {}, 'missing_knowledge': []}
    trials = {'vector_original': [], 'vector_document_diversity': [], 'vector_glossary': []}
    for task in tasks['tasks']:
        a = saved['annotations'].get(task['id'])
        if not a or not a['approved']:
            continue
        if not a['answerable']:
            output['missing_knowledge'].append({'id': task['id'], 'query': task['query'], 'reason': a['notes']})
            continue
        candidates = vector.search(task['query'], VERSION, k=20)['results']
        expanded = task['query'] + ' ' + ' '.join(value for key,value in GLOSSARY.items() if key in task['query'])
        groups = {'vector_original': candidates[:5], 'vector_document_diversity': diverse(candidates),
                  'vector_glossary': vector.search(expanded, VERSION)['results']}
        for mode, items in groups.items():
            trials[mode].append({'id': task['id'], **evidence_metrics(items,a['evidence']),
                                'sources': [{'path': c['path'], 'start': c['start'], 'end': c['end']} for c in items]})
    for mode, rows in trials.items():
        output['experiments'][mode] = {'hits': sum(r['any_evidence_hit_at_5'] for r in rows), 'total': len(rows),
                                      'mean_evidence_recall_at_5': sum(r['evidence_recall_at_5'] for r in rows)/len(rows) if rows else None,
                                      'rows': rows}
    write(ROOT/'runs'/'development_analysis.json',output)
    lines = ['# 开发集证据分析（助手辅助标注）', '',
             '仅用于开发诊断，不是独立人工评测、留出成绩或答案正确率。所有实验只运行本地 Embedding，千问 API 调用为0。', '',
             '| 检索方式 | 证据命中题数@5 | 平均证据召回@5 |', '|---|---|---|']
    n = approved['scored_answerable']
    for mode, result in approved['variants'].items():
        hits = sum(r['any_evidence_hit_at_5'] for r in result['rows'])
        lines.append(f"| {mode} | {hits}/{n} | {result['mean_evidence_recall_at_5']} |")
    lines += ['', '命中题数表示前五片段完整覆盖至少一条核准证据，不表示覆盖所有答案要点。', '', '## 本地候选改进实验', '']
    for mode, result in output['experiments'].items():
        lines.append(f"- {mode}: {result['hits']}/{result['total']}，平均证据召回={result['mean_evidence_recall_at_5']}")
    lines += ['', '只在开发集比较；没有观察到收益的策略不默认启用。', '', '## 仍有漏召回的题目', '']
    for row in trials['vector_original']:
        if not row['any_evidence_hit_at_5']:
            task = next(t for t in tasks['tasks'] if t['id'] == row['id'])
            lines.append(f"- {row['id']}：{task['query']}")
    lines += ['', '## 依据不足或范围外', '']
    for case in output['missing_knowledge']:
        lines.append(f"- {case['id']}：{case['query']} — {case['reason']}")
    (ROOT/'docs'/'DEVELOPMENT_ANALYSIS.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    return {'api_calls': 0, 'approved': approved['approved'], 'pending': approved['pending'],
            'experiments': {k:{a:b for a,b in v.items() if a!='rows'} for k,v in output['experiments'].items()},
            'report': 'docs/DEVELOPMENT_ANALYSIS.md'}
