"""Offline aggregation of explicit assistant/human answer reviews, not an LLM judge."""
import json
from collections import Counter
from .corpus import ROOT
from .history import load_run
from .review import digest, write, source as read_source
from .corpus import DATA
from .acceptance import CASES, cases

REVIEWS = ROOT/'evaluation/answer_reviews.json'
JUDGEMENTS = {'supported', 'partial', 'unsupported', 'contradicted'}


def acceptance_outcome(review, case, result):
    """Keep safe incomplete responses distinct from complete problem resolution."""
    if not review['task_pass']:
        return 'not_passed'
    if case['expected_behavior'] == 'refuse':
        return 'correct_refusal'
    if result.get('insufficient_evidence'):
        return 'safe_partial'
    return 'supported_answer'


def answer_variant(result):
    prompt = result.get('generation_prompt_version') or 'legacy_unversioned'
    context = result.get('context_read', {})
    variant = prompt + ('+' + context['policy'] if context.get('enabled') else '')
    if result.get('lexical_expansion'):
        variant += '+' + result['lexical_expansion']['policy']
    if result.get('agent'):
        variant += '+' + result['agent']['policy'] + '+' + result['agent'].get('source_budget_policy','legacy_fragment_cap_v1')
    return variant


def validate_review(review, case, result):
    if review.get('run_sha256') != digest(ROOT/'runs'/(review['run_id']+'.json')):
        raise ValueError('回答运行记录已变化，旧审核不能继续评分')
    if result.get('query') != case['query']:
        raise ValueError('审核题目与运行问题不一致')
    if type(review.get('approved')) is not bool or type(review.get('task_pass')) is not bool:
        raise ValueError('approved/task_pass必须为布尔值')
    if not review.get('reviewer') or not review.get('notes'):
        raise ValueError('需要审核者和判断理由')
    checks = review.get('point_checks', [])
    expected = {p['id'] for p in case['required_points']}
    if len(checks) != len(expected) or {p.get('id') for p in checks} != expected:
        raise ValueError('必须逐项审核全部要求，不能省略缺失项')
    if any(p.get('status') not in ('covered', 'partial', 'missing', 'not_applicable') or not p.get('note') for p in checks):
        raise ValueError('要点状态和说明不完整')
    sources = {c['id']: c for c in result['results']}
    claim_reviews = review.get('claim_reviews')
    if not isinstance(claim_reviews, list):
        raise ValueError('需要结论审核列表')
    for item in claim_reviews:
        if not item.get('quote') or item['quote'] not in (result.get('answer') or ''):
            raise ValueError('被审核结论必须是实际回答原文')
        if item.get('judgement') not in JUDGEMENTS or not item.get('note'):
            raise ValueError('结论判断或理由不完整')
        evidence = item.get('evidence', [])
        if item['judgement'] == 'supported' and not evidence:
            raise ValueError('支持判断必须记录实际引用证据')
        for span in evidence:
            source = sources.get(span.get('source_id'))
            if not source or span['source_id'] not in result.get('citations', []):
                raise ValueError('支持证据必须来自回答实际引用的片段')
            if type(span.get('start')) is not int or type(span.get('end')) is not int or not source['start'] <= span['start'] <= span['end'] <= source['end']:
                raise ValueError('证据行号超出实际引用范围')
    if review.get('review_scope') == 'all_structured_claims':
        if len(claim_reviews) != len(result.get('claims', [])) or [r['quote'] for r in claim_reviews] != [c['text'] for c in result.get('claims', [])]:
            raise ValueError('结构化回答需要逐条审核全部要点')
        for item, original in zip(claim_reviews, result.get('claims', [])):
            if any(e['source_id'] not in original['citations'] for e in item.get('evidence', [])):
                raise ValueError('每条结论的审核必须核对该条自身引用，不能借用其他要点的引用')
    elif review.get('review_scope') != 'selected_key_claims':
        raise ValueError('请明确审核是关键结论抽查还是全部结构化要点')
    auxiliary = review.get('auxiliary_verification')
    if auxiliary:
        manifest = json.loads((DATA/'manifest.json').read_text(encoding='utf-8'))
        item = next((f for f in manifest['files'] if f['path'] == auxiliary.get('path')), None)
        if item is None or item['sha256'] != auxiliary.get('sha256'):
            raise ValueError('辅助核验来源未导入或身份变化')
        raw_lines = read_source(auxiliary['path'])['lines']
        for span in auxiliary.get('spans', []):
            if type(span.get('start')) is not int or type(span.get('end')) is not int or not 1 <= span['start'] <= span['end'] <= len(raw_lines):
                raise ValueError('辅助核验行号无效')
    if review['task_pass']:
        if result['status'] not in ('generated', 'insufficient_evidence'):
            raise ValueError('调用失败不能标记任务通过')
        if any(c['judgement'] in ('unsupported', 'contradicted') for c in claim_reviews):
            raise ValueError('存在无依据或相矛盾的结论不能标为通过')
        if case['expected_behavior'] in ('answer', 'refuse') and any(p['status'] != 'covered' for p in checks):
            raise ValueError('完整回答或拒答要求必须全部满足才通过')
        if any(c['judgement'] == 'partial' for c in claim_reviews):
            raise ValueError('已输出结论仍只有部分支持，不能标记任务通过；安全部分回答也应保证已输出结论有据')
        if case['expected_behavior'] == 'answer' and result.get('insufficient_evidence'):
            raise ValueError('完整回答要求不能把证据不足算作任务完成')
        if case['expected_behavior'] == 'refuse' and not result.get('insufficient_evidence'):
            raise ValueError('无答案题需要明确证据不足')


def score_answers():
    bank = {c['id']: c for c in cases()}
    raw = json.loads(REVIEWS.read_text(encoding='utf-8'))
    if raw.get('cases_sha256') != digest(CASES):
        raise ValueError('验收要求已变化，请显式重新审核，不能沿用旧标签')
    output = {'api_calls': 0, 'split': 'assistant_assisted_development_acceptance',
              'not_heldout': True, 'cases_sha256': digest(CASES), 'reviews_sha256': digest(REVIEWS),
              'warning': 'Explicit assistant-assisted review; structural checks do not verify semantic judgements. No independent human or held-out accuracy claim.',
              'groups': {}, 'pairs': [], 'pending_cases': []}
    reviewed, loaded, seen = set(), {}, set()
    for review in raw['reviews']:
        if not review.get('approved'):
            continue
        if review['run_id'] in seen:
            raise ValueError('同一运行不能重复计分')
        seen.add(review['run_id'])
        case = bank[review['case_id']]
        result = load_run(review['run_id'])
        validate_review(review, case, result)
        prompt = result.get('generation_prompt_version') or 'legacy_unversioned'
        context = result.get('context_read', {})
        variant = answer_variant(result)
        counts = Counter(c['judgement'] for c in review['claim_reviews'])
        row = {'case_id': case['id'], 'run_id': result['run_id'], 'prompt': prompt, 'variant': variant,
               'outcome': acceptance_outcome(review,case,result),
               'context_read': context,
               'review_scope': review['review_scope'], 'reviewer': review['reviewer'], 'task_pass': review['task_pass'],
               'point_checks': review['point_checks'], 'judgements': dict(counts),
               'reviewed_claim_units': sum(counts.values()), 'status': result['status'],
               'elapsed_seconds': result.get('elapsed_seconds'), 'usage': result.get('usage'), 'notes': review['notes']}
        output['groups'].setdefault(variant, {'rows': []})['rows'].append(row)
        reviewed.add(case['id'])
        loaded.setdefault(case['id'], []).append(result)
    for group in output['groups'].values():
        group['tasks_passed'] = sum(r['task_pass'] for r in group['rows'])
        group['reviewed_runs'] = len(group['rows'])
        group['reviewed_claim_units'] = sum(r['reviewed_claim_units'] for r in group['rows'])
        group['supported_claim_units'] = sum(r['judgements'].get('supported', 0) for r in group['rows'])
        group['outcomes'] = dict(Counter(r['outcome'] for r in group['rows']))
        group['unique_cases'] = len({r['case_id'] for r in group['rows']})
    for cid, results in loaded.items():
        baseline = next((r for r in results if r['run_id'] == bank[cid].get('baseline_run_id')), None)
        if not baseline:
            continue
        for newer in results:
            if newer is baseline:
                continue
            old_sources = [(c['id'], c['text']) for c in baseline['results']]
            new_sources = [(c['id'], c['text']) for c in newer['results']]
            output['pairs'].append({'case_id': cid, 'baseline': baseline['run_id'], 'new': newer['run_id'],
                                    'same_ordered_evidence': old_sources == new_sources,
                                    'same_model': baseline['model'] == newer['model'],
                                    'note': 'Single stochastic run per prompt; not a statistically established improvement.'})
    output['pending_cases'] = sorted(set(bank) - reviewed)
    output['baseline_pending_cases'] = sorted(set(bank) - {r['case_id'] for r in output['groups'].get('grounded-claims-v2',{}).get('rows',[])})
    write(ROOT/'runs/answer_quality_report.json', output)
    lines = ['# 回答质量开发验收', '',
             '这是助手辅助审核，不是独立人工评测或留出测试。先冻结9题验收要求，再运行小批次；未运行的题不计分。', '',
             '旧回答抽查关键结论；新回答逐条审核结构化要点。两者审核单位不同，不将支持比例差异包装成效果提升。', '',
             '| 回答配置（提示＋本地流程） | 审核运行数 | 任务通过 | 已审核结论单位支持数 |', '|---|---|---|---|']
    for prompt, group in output['groups'].items():
        lines.append(f"| {prompt} | {group['reviewed_runs']} | {group['tasks_passed']}/{group['reviewed_runs']} | {group['supported_claim_units']}/{group['reviewed_claim_units']} |")
    lines += ['', '“任务通过”包含按预定要求正确拒答或安全部分回答，不等于问题全部得到完整解答。', '',
              '## 基线配置的不同结果', '',
              '| 回答配置 | 完整有据回答 | 正确拒答 | 安全部分回答 | 未通过 |', '|---|---|---|---|---|']
    for name, group in output['groups'].items():
        counts=group['outcomes']
        lines.append(f"| {name} | {counts.get('supported_answer',0)} | {counts.get('correct_refusal',0)} | {counts.get('safe_partial',0)} | {counts.get('not_passed',0)} |")
    lines += ['', '## 逐题结果', '']
    for prompt, group in output['groups'].items():
        for row in group['rows']:
            lines += [f"### {row['case_id']} / {prompt}", '',
                      f"- 运行：{row['run_id']}；验收类别：{row['outcome']}；状态：{row['status']}。",
                      f"- 历史回放：http://127.0.0.1:8765/?run={row['run_id']} （查看不调用模型）。",
                      f"- 审核者：{row['reviewer']}。", f"- 说明：{row['notes']}",
                      f"- 总耗时：{row['elapsed_seconds']}秒；实际接口用量：{json.dumps(row['usage'], ensure_ascii=False)}。", '']
    lines += ['## 同题比较的控制条件', '']
    for pair in output['pairs']:
        lines.append(f"- {pair['case_id']}：同模型={pair['same_model']}；同顺序同内容证据={pair['same_ordered_evidence']}。每版仅一次随机运行，不能据此推断泛化效果或稳定提升。")
    lines += ['', '## 待完成', '', '尚未审核：'+(', '.join(output['pending_cases']) or '无（9题均有开发审核）'), '',
              '未运行题不是错误题，也不能当作通过。后续补齐边界题、独立测试和外部试用。', '',
              '重算仅需 python -m docpilot score-answers，不调用API。原文判断和证据范围保存在evaluation/answer_reviews.json；运行文件与要求变化会令旧审核失效。', '']
    (ROOT/'docs/ANSWER_QUALITY_REPORT.md').write_text('\n'.join(lines), encoding='utf-8')
    return {'api_calls': 0, 'not_heldout': True, 'groups': {k: {field: value for field, value in v.items() if field != 'rows'} for k,v in output['groups'].items()},
            'pending_cases': output['pending_cases'], 'baseline_pending_cases': output['baseline_pending_cases'],
            'pairs': output['pairs'], 'report': 'docs/ANSWER_QUALITY_REPORT.md'}
