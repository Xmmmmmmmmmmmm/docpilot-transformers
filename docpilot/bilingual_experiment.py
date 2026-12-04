"""Offline comparison of lexical additions and a discarded vector-expansion control."""
import json
from datetime import datetime, timezone
from .corpus import ROOT, VERSION
from .retrieval import Searcher
from .bilingual import BilingualSearcher, ADDITIONS, POLICY
from .vector import VectorSearcher, HybridSearcher
from .ranking import rerank
from .review import state, evidence_metrics, digest, write, ANNOTATIONS
from .acceptance import cases, CASES

PROBES = ROOT/'evaluation/decode_retrieval_cases.jsonl'


def saved_answer_validation():
    """Read the one-attempt verification if present, never initiate generation."""
    from .answer_review import REVIEWS, validate_review
    from .history import load_run
    plan_path, result_path = ROOT/'runs/decode_validation_plan.json', ROOT/'runs/decode_generation_20261201.json'
    if not plan_path.exists() or not result_path.exists():
        return None
    plan = json.loads(plan_path.read_text(encoding='utf-8'))
    trial = json.loads(result_path.read_text(encoding='utf-8'))
    if plan['cases_sha256'] != digest(CASES):
        raise ValueError('回答验收题集变化，请显式重新核验')
    old,new = load_run(plan['baseline_run_id']),load_run(trial['run_id'])
    if plan['baseline_sha256'] != digest(ROOT/'runs'/(old['run_id']+'.json')) or trial['run_sha256'] != digest(ROOT/'runs'/(new['run_id']+'.json')):
        raise ValueError('回答对照运行内容变化')
    if plan['new_source_ids'] != [c['id'] for c in new['results']]:
        raise ValueError('实际生成证据与离线计划不同')
    saved = json.loads(REVIEWS.read_text(encoding='utf-8'))
    if saved['cases_sha256'] != digest(CASES):
        raise ValueError('审核题集身份变化')
    labels = {r['run_id']:r for r in saved['reviews'] if r.get('approved')}
    if old['run_id'] not in labels or new['run_id'] not in labels:
        return {'status':'pending_semantic_review','new_run_id':new['run_id']}
    case = next(c for c in cases() if c['id']==trial['case_id'])
    for r in (old,new):
        validate_review(labels[r['run_id']],case,r)
    controls = {'same_query':old['query']==new['query'], 'same_prompt_version':old['generation_prompt_version']==new['generation_prompt_version'],
                'same_configured_model':old['model']==new['model'],'same_corpus':old['corpus_sha256']==new['corpus_sha256'],
                'rewrite_disabled':old['rewrite']['status']==new['rewrite']['status']=='disabled',
                'context_disabled':not old.get('context_read',{}).get('enabled') and not new.get('context_read',{}).get('enabled')}
    if not all(controls.values()):
        raise ValueError('回答对照控制条件不一致')
    return {'status':'reviewed','old_run_id':old['run_id'],'new_run_id':new['run_id'],
            'old_pass':labels[old['run_id']]['task_pass'],'new_pass':labels[new['run_id']]['task_pass'],
            'controls':controls,'observed_seconds':{'old':old['elapsed_seconds'],'new':new['elapsed_seconds']},
            'new_usage':new['usage'],'generation_attempts':trial['model_calls'],
            'reviewer':labels[new['run_id']]['reviewer'],'reviews_sha256':digest(REVIEWS)}


class ExpandedVectorControl:
    """Experiment only; selected serving path keeps the original vector query."""
    def __init__(self, vector):
        self.vector = vector

    def search(self, query, version, k=5, expand=True):
        extra = ' '.join(v for term,v in ADDITIONS.items() if expand and term in query)
        return self.vector.search(query + (' '+extra if extra else ''), version, k=k)


def compact(items):
    return [{k:c[k] for k in ('id','path','start','end')} for c in items]


def compare():
    tasks, saved = state()
    old, new = Searcher(), BilingualSearcher()
    vector = VectorSearcher(old.chunks)
    searchers = {'baseline': HybridSearcher(old,vector), 'lexical_terms': HybridSearcher(new,vector),
                 'lexical_and_vector_terms': HybridSearcher(new,ExpandedVectorControl(vector))}
    probes = [json.loads(line) for line in PROBES.read_text(encoding='utf-8').splitlines() if line.strip()]
    output = {'created_at':datetime.now(timezone.utc).isoformat(),'api_calls':0,'not_heldout':True,
              'policy':POLICY,'additions':ADDITIONS,'identity':tasks['identity'],
              'annotations_sha256':digest(ANNOTATIONS),'probe_sha256':digest(PROBES),'embedding':vector.meta,
              'implementation_sha256':{f:digest(ROOT/'docpilot'/f) for f in ('bilingual.py','retrieval.py','vector.py','ranking.py','bilingual_experiment.py')},
              'warning':'Known failure and same-family author-written probes; assistant source labels, not held-out evaluation.',
              'variants':{}}
    for name, searcher in searchers.items():
        evidence_rows, probe_rows, acceptance = [], [], []
        for task in tasks['tasks']:
            a = saved['annotations'].get(task['id'])
            if not a or not a['approved'] or not a['answerable']:
                continue
            found = rerank(searcher.search(task['query'],VERSION,k=40),task['query'])['results']
            evidence_rows.append({'id':task['id'], **evidence_metrics(found,a['evidence']), 'sources':compact(found),
                                  'new_term_triggered':any(term in task['query'] for term in ADDITIONS)})
        for probe in probes:
            found = rerank(searcher.search(probe['query'],VERSION,k=40),probe['query'])['results']
            probe_rows.append({'id':probe['id'],'query':probe['query'],**evidence_metrics(found,probe['evidence']),
                               'sources':compact(found)})
        for case in cases():
            found = rerank(searcher.search(case['query'],VERSION,k=40),case['query'])['results']
            acceptance.append({'id':case['id'],'query':case['query'],'sources':compact(found)})
        output['variants'][name] = {'approved_hits':sum(r['any_evidence_hit_at_5'] for r in evidence_rows),
                                    'approved_total':len(evidence_rows),
                                    'approved_mean_recall':sum(r['evidence_recall_at_5'] for r in evidence_rows)/len(evidence_rows),
                                    'approved_triggered':sum(r['new_term_triggered'] for r in evidence_rows),
                                    'probe_hits':sum(r['any_evidence_hit_at_5'] for r in probe_rows),'probe_total':len(probe_rows),
                                    'evidence_rows':evidence_rows,'probe_rows':probe_rows,'acceptance_sources':acceptance}
    base, selected = output['variants']['baseline'], output['variants']['lexical_terms']
    output['approved_changed_cases'] = [new['id'] for old,new in zip(base['evidence_rows'],selected['evidence_rows'])
                                       if old['sources'] != new['sources']]
    output['acceptance_changed_cases'] = [new['id'] for old,new in zip(base['acceptance_sources'],selected['acceptance_sources'])
                                         if old['sources'] != new['sources']]
    output['answer_validation'] = saved_answer_validation()
    write(ROOT/'runs/bilingual_comparison.json',output)
    lines=['# 中文生成术语增强检索（2026-12-01）','',
           '问题：user-02在基线中未取到动态切片示例；中文问题不含英文API，原术语表也没有覆盖解码、提示词等词，BM25没有有效候选，融合实际退化为向量排序。','',
           '三个预定方案：原基线、只增强关键词词表、同时给向量查询增加这些词。不增加模型调用，未改语料、向量权重或原始英文词覆盖排序。','',
           '| 方案 | 原17题证据命中@5 | 平均证据召回@5 | 同主题开发探针命中@5 |', '|---|---|---|---|']
    for name,v in output['variants'].items():
        lines.append(f"| {name} | {v['approved_hits']}/{v['approved_total']} | {v['approved_mean_recall']:.4f} | {v['probe_hits']}/{v['probe_total']} |")
    lines += ['',f"原17题中触发新增词的题数：{selected['approved_triggered']}。指标不退步不能证明新增词对其他主题有效。",'',
              '探针包含已知失败、既有回显题和6条同主题自编问题，均是开发数据；不是独立测试，也不能当问答正确率。','',
              '## 选择与边界','',
              '- 选择只增强关键词：已将目标切片片段带入前五，同时保留原向量查询，避免增加另一种编码输入变化。',
              '- Serving只使用6个公开列出的词项，不读取题集、来源标签、题号或文件路径。不提供input_length等标准答案代码来路由。',
              '- 新模式hybrid_bilingual显式可选，原BM25/vector/hybrid/hybrid_terms行为保留。LLM改写不是必要条件。',
              '- 多义词、否定表达、超出词表的改写仍可能失败。只是领域小词表，不是通用翻译器。','',
              '## 目标题逐条候选','']
    for name,v in output['variants'].items():
        row=next(r for r in v['probe_rows'] if r['id']=='target-user-02')
        lines += [f'### {name}','']
        for i,c in enumerate(row['sources'],1):
            lines.append(f"{i}. {c['path']}:{c['start']}-{c['end']}")
        lines.append('')
    validation=output['answer_validation']
    if validation and validation['status']=='reviewed':
        lines += ['## 一次真实生成验收','',
                  f"同题旧运行未通过={not validation['old_pass']}；新运行通过={validation['new_pass']}。同原问题、提示版本、配置模型和语料，关闭模型改写与补读。",
                  f"新增生成尝试{validation['generation_attempts']}次；实际usage：{json.dumps(validation['new_usage'],ensure_ascii=False)}。",
                  f"耗时观测：旧{validation['observed_seconds']['old']}秒，新{validation['observed_seconds']['new']}秒；单次样本不作为稳定延迟提升。",
                  f"新回答：http://127.0.0.1:8765/?run={validation['new_run_id']}", '',
                  '三条主结论均经助手核对所引原文：decoder-only范围、BatchEncoding的input_ids.shape[1]与chat template张量的shape[1]。未执行文档中的模型代码。', '',
                  '这是已知失败题的开发修复，不是独立测试。新模式只生成验收了这一题；原九题基线6/9记录保留，不能把单题通过替换进去宣称新模式7/9。','']
    lines += ['## 复现','', '```powershell','.\\.venv\\Scripts\\python.exe -m docpilot compare-bilingual','```','',
              '该命令只用本地索引。运行身份、词表、模型与代码hash、17题逐题结果、探针及9题候选均保存到runs/bilingual_comparison.json。', '',
              '检索改进不代表生成任务已通过；真实回答验证及逐条审核另行保存，原失败运行与标签不覆盖。','']
    (ROOT/'docs/BILINGUAL_RETRIEVAL.md').write_text('\n'.join(lines),encoding='utf-8')
    return {'api_calls':0,'not_heldout':True,
            'variants':{name:{k:v for k,v in data.items() if k not in ('evidence_rows','probe_rows','acceptance_sources')} for name,data in output['variants'].items()},
            'approved_changed_cases':output['approved_changed_cases'],'acceptance_changed_cases':output['acceptance_changed_cases'],
            'answer_validation':output['answer_validation'],'report':'docs/BILINGUAL_RETRIEVAL.md'}
