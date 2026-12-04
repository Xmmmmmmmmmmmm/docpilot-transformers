"""Frozen prospective evaluation, explicit call budgets and offline review scoring."""
import json
import hashlib
import uuid
from pathlib import Path
from .corpus import ROOT, VERSION
from .review import digest, write
from .service import Assistant, settings
from .agent import Agent
from .evidence_agent import EvidenceAgent
from .llm import native_options
from .answer_review import validate_review, acceptance_outcome
from .history import load_run

PROTOCOL = ROOT/'evaluation/quality_protocol_v1.json'
CASE_FILE = ROOT/'evaluation/quality_cases_v1.jsonl'
REVIEWS = ROOT/'evaluation/quality_reviews_v1.json'
VARIANTS = ('fixed', 'native', 'evidence')


def suite():
    protocol = json.loads(PROTOCOL.read_text(encoding='utf-8'))
    if protocol['cases_sha256'] != digest(CASE_FILE):
        raise ValueError('Quality cases changed; create a new protocol version')
    recipe = json.loads((ROOT/'evaluation/corpus_recipe.json').read_text(encoding='utf-8'))
    if protocol['corpus_sha256'] != recipe['expected_index_sha256'] or protocol['version'] != VERSION:
        raise ValueError('Quality protocol corpus differs')
    rows = [json.loads(line) for line in CASE_FILE.read_text(encoding='utf-8').splitlines() if line.strip()]
    if len(rows) != len({r['id'] for r in rows}) or not rows:
        raise ValueError('Duplicate or missing quality cases')
    for row in rows:
        if row['split'] not in ('development', 'prospective_test') or not row['required_points']:
            raise ValueError('Invalid quality split or requirements')
        if row['expected_behavior'] not in ('answer', 'partial_or_refuse', 'refuse') or not 0 < len(row['query']) <= 800:
            raise ValueError('Invalid quality case')
    return protocol, {r['id']: r for r in rows}


def run(case_ids, variants=('evidence',), split='development', execute=False, max_calls=3, per_agent_calls=3):
    protocol, bank = suite()
    if split not in ('development', 'prospective_test'):
        raise ValueError('Unknown split')
    if not case_ids or len(case_ids) != len(set(case_ids)) or not variants or len(variants) != len(set(variants)):
        raise ValueError('Select unique cases and variants')
    if any(v not in VARIANTS for v in variants) or any(c not in bank or bank[c]['split'] != split for c in case_ids):
        raise ValueError('Cases/variants do not match the selected split')
    if type(max_calls) is not int or not 1 <= max_calls <= 9 or type(per_agent_calls) is not int or per_agent_calls not in (2, 3):
        raise ValueError('Batch limit is 1–9 requests; Agent limit is 2 or 3')
    bound = len(case_ids)*sum(1 if v == 'fixed' else per_agent_calls for v in variants)
    if bound > max_calls:
        raise ValueError(f'Worst-case request count {bound} exceeds explicit batch limit {max_calls}')
    plan = {'protocol': protocol['id'], 'protocol_sha256': digest(PROTOCOL), 'cases_sha256': digest(CASE_FILE),
            'split': split, 'variants': list(variants), 'case_ids': list(case_ids),
            'model': protocol['model'], 'backend': protocol['backend'],
            'max_model_calls': max_calls, 'worst_case_calls': bound, 'per_agent_calls': per_agent_calls,
            'max_output_tokens_per_request': 1800, 'api_calls': 0,
            'review_type': 'assistant_assisted_not_independent', 'status': 'plan', 'rows': []}
    if not execute:
        return plan
    config = settings()
    if config['DOCPILOT_MODEL'] != protocol['model']:
        raise ValueError('Configured model differs from frozen protocol')
    if not config.get('DOCPILOT_API_KEY'):
        raise ValueError('Model credentials not configured')
    if digest(ROOT/'data/index.json') != protocol['corpus_sha256']:
        raise ValueError('Current index differs from frozen protocol')
    plan.update(status='running', request_options=native_options(config),
                endpoint_sha256=hashlib.sha256(config['DOCPILOT_BASE_URL'].rstrip('/').encode()).hexdigest(),
                code_sha256={name: digest(ROOT/name) for name in (
                    'docpilot/agent.py', 'docpilot/evidence_agent.py', 'docpilot/evidence_ledger.py',
                    'docpilot/answering.py', 'docpilot/service.py', 'docpilot/agent_tools.py', 'docpilot/llm.py')})
    destination = ROOT/'runs'/('quality_batch_'+uuid.uuid4().hex+'.json')
    plan['batch_path'] = destination.relative_to(ROOT).as_posix()
    write(destination, plan)
    assistant = Assistant()
    for cid in case_ids:
        for variant in variants:
            query = bank[cid]['query']
            if variant == 'fixed':
                result = assistant.ask(query, generate=True, backend=protocol['backend'], non_thinking=True)
            else:
                cls = EvidenceAgent if variant == 'evidence' else Agent
                result = cls(assistant).ask(query, backend=protocol['backend'], max_model_calls=per_agent_calls)
            plan['rows'].append({'case_id': cid, 'variant': variant, 'run_id': result['run_id'],
                                 'run_sha256': digest(ROOT/'runs'/(result['run_id']+'.json')),
                                 'status': result['status'], 'model_calls': result['model_calls'],
                                 'usage': result.get('usage'), 'semantic_review': 'pending'})
            plan['api_calls'] = sum(r['model_calls'] for r in plan['rows'])
            if plan['api_calls'] > max_calls:
                raise RuntimeError('A runner exceeded its declared request limit')
            if result['status'] in ('agent_failed', 'agent_stopped', 'model_error', 'generation_failed'):
                plan['status'] = 'stopped_after_failure'; write(destination, plan); return plan
            write(destination, plan)
    plan['status'] = 'completed'
    write(destination, plan)
    return plan


def score(batch):
    protocol, bank = suite()
    path = Path(batch)
    if not path.is_absolute():
        path = ROOT/path
    data = json.loads(path.read_text(encoding='utf-8'))
    if data['protocol_sha256'] != digest(PROTOCOL) or data['cases_sha256'] != digest(CASE_FILE):
        raise ValueError('Batch protocol identity changed')
    raw = json.loads(REVIEWS.read_text(encoding='utf-8'))
    if raw['protocol_sha256'] != digest(PROTOCOL):
        raise ValueError('Reviews belong to a different protocol')
    explicit = {}
    for review in raw['reviews']:
        if review.get('approved'):
            if review['run_id'] in explicit:
                raise ValueError('Duplicate approved review')
            explicit[review['run_id']] = review
    report = {'api_calls': 0, 'protocol': protocol['id'], 'split': data['split'],
              'review_type': 'assistant_assisted_not_independent', 'variants': {}}
    audit=None;gold={}
    if data['split']=='prospective_test':
        from .prospective import source_audit
        audit,audit_sha=source_audit()
        gold={row['case_id']:row for row in audit['rows']}
        report['source_audit_sha256']=audit_sha
    seen = set()
    for row in data['rows']:
        if row['run_id'] in seen or row['variant'] not in VARIANTS or row['case_id'] not in bank or bank[row['case_id']]['split'] != data['split']:
            raise ValueError('Invalid batch row')
        seen.add(row['run_id'])
        result = load_run(row['run_id'])
        if row['run_sha256'] != digest(ROOT/'runs'/(row['run_id']+'.json')):
            raise ValueError('Batch run changed')
        if result['query'] != bank[row['case_id']]['query']:
            raise ValueError('Run does not match case')
        expected_policy={'native':'bounded-native-tools-v1','evidence':'evidence-ledger-v1'}
        if row['variant'] in expected_policy and result.get('agent',{}).get('policy') != expected_policy[row['variant']]:
            raise ValueError('Run Agent policy differs from batch variant')
        if row['variant']=='fixed' and result.get('agent'):
            raise ValueError('Fixed baseline cannot contain an Agent run')
        if result['model'] != protocol['model'] or result['corpus_sha256'] != protocol['corpus_sha256']:
            raise ValueError('Run model/corpus differs from protocol')
        group = report['variants'].setdefault(row['variant'], {'runs': 0, 'model_calls': 0, 'total_tokens': 0,
                  'elapsed_seconds': [], 'tool_successes': 0, 'tool_rejections': 0,
                  'reviewed': 0, 'task_passed': 0, 'outcomes': {}, 'pending_review': [],
                  'reviewed_points':0,'covered_points':0,'required_point_coverage':None,
                  'retrieval_eligible_points':0,'retrieval_hit_points':0,
                  'retrieval_evidence_recall': None})
        group['runs'] += 1; group['model_calls'] += result['model_calls']
        group['total_tokens'] += (result.get('usage') or {}).get('total_tokens', 0)
        group['elapsed_seconds'].append(result['elapsed_seconds'])
        if audit:
            from .prospective import evidence_hits
            hits=evidence_hits(result,gold[row['case_id']],audit)
            group['retrieval_eligible_points']+=hits['eligible_points']
            group['retrieval_hit_points']+=hits['hit_points']
        events = result.get('agent', {}).get('events', [])
        group['tool_successes'] += sum(e['event'] == 'tool_result' for e in events)
        group['tool_rejections'] += result.get('agent', {}).get('counters', {}).get('tool_rejections', 0)
        review = explicit.get(row['run_id'])
        if review:
            if review['case_id'] != row['case_id']:
                raise ValueError('Review case differs from batch')
            validate_review(review, bank[row['case_id']], result)
            group['reviewed'] += 1; group['task_passed'] += review['task_pass']
            group['reviewed_points'] += len(review['point_checks'])
            group['covered_points'] += sum(p['status']=='covered' for p in review['point_checks'])
            outcome = acceptance_outcome(review, bank[row['case_id']], result)
            group['outcomes'][outcome] = group['outcomes'].get(outcome, 0)+1
        else:
            group['pending_review'].append(row['run_id'])
    for group in report['variants'].values():
        if group['reviewed_points']:
            group['required_point_coverage']=group['covered_points']/group['reviewed_points']
        if group['retrieval_eligible_points']:
            group['retrieval_evidence_recall']=group['retrieval_hit_points']/group['retrieval_eligible_points']
    return report


def report(batch, output=None):
    """Render a reproducible comparison; pending reviews are never successes."""
    from html import escape
    summary=score(batch)
    path=Path(batch)
    if not path.is_absolute():path=ROOT/path
    data=json.loads(path.read_text(encoding='utf-8'))
    names={'fixed':'固定RAG','native':'原生工具Agent','evidence':'证据清单Agent'}
    def cell(value):return escape(str(value)).replace('|','\\|').replace('\n',' ')
    lines=['# 问答流程对照报告','',
           f"协议：{data['protocol']}；分组：{data['split']}；模型：{cell(data['model'])}；后端：{data['backend']}。",'',
           f"本批实际请求 {data['api_calls']} 次，上限 {data['max_model_calls']} 次。报告生成调用模型 0 次。",'',
           '| 流程 | 运行数 | 已审核 | 任务通过 | 模型请求 | tokens | 逐次耗时（秒） | 补充工具成功/拒绝 |',
           '|---|---:|---:|---|---:|---:|---|---|']
    for variant,group in summary['variants'].items():
        accepted=f"{group['task_passed']}/{group['reviewed']}" if group['reviewed'] else f"待审核（{len(group['pending_review'])}条）"
        if group['reviewed'] and group['pending_review']:accepted+=f"（另有{len(group['pending_review'])}条待审核）"
        times=', '.join(f'{t:.3f}' for t in group['elapsed_seconds'])
        lines.append(f"| {names[variant]} | {group['runs']} | {group['reviewed']} | {accepted} | {group['model_calls']} | {group['total_tokens']} | {times} | {group['tool_successes']}/{group['tool_rejections']} |")
    lines+=['','任务通过按显式审核统计，完整回答、正确拒答、安全部分回答分别保留。模型自报的覆盖状态不参与计分。',
            '本批为串行小样本观察，首次加载、缓存及网络变化会影响耗时；表中耗时不用于宣称稳定性能优势。','',
            '## 逐题记录','']
    if summary.get('source_audit_sha256'):
        lines[lines.index('## 逐题记录'):lines.index('## 逐题记录')]=[
            '来源审核SHA256：`'+summary['source_audit_sha256']+'`。',
            *[f"{names[v]}：前五原文完整覆盖标注依据点 {g['retrieval_hit_points']}/{g['retrieval_eligible_points']}。" for v,g in summary['variants'].items()],
            '该指标包含部分可用依据；资料不足/范围外要点不进入分母，命中不表示答案完整或正确。','']
    reviews={r['run_id']:r for r in json.loads(REVIEWS.read_text(encoding='utf-8'))['reviews'] if r.get('approved')}
    for row in data['rows']:
        result=load_run(row['run_id']);review=reviews.get(row['run_id'])
        lines += [f"### {row['case_id']} / {names[row['variant']]}",'',
                  f"状态：{result['status']}；提示：{result.get('generation_prompt_version','unversioned')}。",'',
                  f"[历史回放](http://127.0.0.1:8765/?run={row['run_id']})（服务启动后读取本地记录，0次模型请求）。",'']
        if review:
            lines += [f"审核者：{cell(review['reviewer'])}。",'',cell(review['notes']),'']
            for point in review['point_checks']:
                lines.append(f"- {point['id']}：{point['status']}；{cell(point['note'])}")
            lines.append('')
        else:lines += ['语义审核：待完成。','']
    lines+=['## 复现','',f"批次文件：`{path.name}`。",'',
            f"题集SHA256：`{data['cases_sha256']}`。",'',
            f"协议SHA256：`{data['protocol_sha256']}`。",'',
            '运行hash、代码hash、请求选项与端点标识保存在批次JSON中；审核绑定原始运行。',
            '前瞻题按附加来源审核计算依据点覆盖；其他分组未标注gold时保留为空。','']
    markdown='\n'.join(lines)
    destination=None
    if output:
        destination=Path(output)
        if not destination.is_absolute():destination=ROOT/destination
        destination=destination.resolve()
        if destination.suffix!='.md' or not any(destination.is_relative_to((ROOT/d).resolve()) for d in ('docs','runs')):
            raise ValueError('Comparison reports must be .md files within docs/ or runs/')
        from .distribution import reject_secrets
        reject_secrets(markdown.encode())
        destination.parent.mkdir(parents=True,exist_ok=True)
        destination.write_text(markdown,encoding='utf-8')
    return {'api_calls':0,'output':str(destination) if destination else None,'markdown':markdown}
