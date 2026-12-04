"""Offline, post-hoc user-task review; keep the frozen evidence audit intact."""
import json
from pathlib import Path
from .corpus import ROOT
from .review import digest
from . import quality_eval

ASSESSMENTS = ROOT/'evaluation/task_reviews_v1.json'
OUTCOMES = {'solved': '解决', 'partial': '部分解决', 'unresolved': '未解决', 'correct_refusal': '合理拒答'}
IMPACTS = {'none', 'minor', 'potentially_material', 'major_confirmed'}


def validate_entry(entry, row, case, result):
    if entry.get('case_id') != row['case_id'] or entry.get('run_id') != row['run_id'] or entry.get('run_sha256') != row['run_sha256']:
        raise ValueError('Task review does not match the original run')
    if entry.get('outcome') not in OUTCOMES or entry.get('error_impact') not in IMPACTS:
        raise ValueError('Unknown task outcome or error impact')
    if not entry.get('reviewer') or not entry.get('reason') or not entry.get('unresolved_or_flaw'):
        raise ValueError('Task review requires an explicit rationale and limitation')
    if entry['outcome'] == 'correct_refusal' and case['expected_behavior'] != 'refuse':
        raise ValueError('An unanswered in-scope question is not a correct scope refusal')
    if entry['outcome'] in ('solved', 'partial') and not result.get('claims'):
        raise ValueError('A useful answer must contain reviewed claims')
    if entry['outcome'] == 'solved' and entry['error_impact'] not in ('none', 'minor'):
        raise ValueError('Material operational risk cannot be labeled fully solved')
    if entry['error_impact'] == 'major_confirmed' and not entry.get('major_error_evidence'):
        raise ValueError('A confirmed major error requires concrete supporting evidence')


def score(batch='runs/quality_batch_final_prospective_20261201.json'):
    # Existing scorer checks original run, model, corpus, protocol and strict reviews.
    strict = quality_eval.score(batch)
    path = Path(batch)
    if not path.is_absolute():
        path = ROOT/path
    data = json.loads(path.read_text(encoding='utf-8'))
    reviews = json.loads(ASSESSMENTS.read_text(encoding='utf-8'))
    if reviews.get('type') != 'posthoc_task_review' or reviews.get('protocol_sha256') != digest(quality_eval.PROTOCOL) or reviews.get('strict_reviews_sha256') != digest(quality_eval.REVIEWS):
        raise ValueError('Task reviews are not bound to the original protocol/audit')
    _, bank = quality_eval.suite()
    by_id = {}
    for entry in reviews['reviews']:
        if entry['run_id'] in by_id:
            raise ValueError('Duplicate task review')
        by_id[entry['run_id']] = entry
    rows = []; counts = {}; impacts = {}; pending = []
    for row in data['rows']:
        entry = by_id.get(row['run_id'])
        if not entry or entry.get('approved') is not True:
            pending.append(row['run_id']); continue
        result = quality_eval.load_run(row['run_id'])
        validate_entry(entry, row, bank[row['case_id']], result)
        rows.append(entry)
        counts[entry['outcome']] = counts.get(entry['outcome'], 0)+1
        impacts[entry['error_impact']] = impacts.get(entry['error_impact'], 0)+1
    return {'api_calls': 0, 'type': 'posthoc_task_review', 'review_type': 'assistant_assisted_not_independent',
            'not_a_model_improvement': True, 'task_reviews_sha256': digest(ASSESSMENTS),
            'batch_sha256': digest(path), 'reviewed': len(rows), 'pending': pending,
            'outcomes': counts, 'error_impacts': impacts, 'rows': rows, 'original_strict_review': strict,
            'note': 'Same saved answers, additional user-task rubric. No new model run or performance gain.'}


def report(batch='runs/quality_batch_final_prospective_20261201.json', output=None):
    result = score(batch)
    def cell(text):
        return str(text).replace('|', '\\|').replace('\n', ' ')
    lines = ['# 用户任务与证据质量：补充审核', '',
             '日期：2026-12-03。按所有者确认的实用性口径，重新审阅同一批历史回答；这是事后补充审核，不是模型效果提升。原冻结协议、答案和严格审核均保留。', '',
             '审核者为Codex，属于助手辅助审核；未替代实际用户试用。', '',
             '| 用户任务结果 | 数量 |', '|---|---:|']
    for key, label in OUTCOMES.items():
        lines.append(f"| {label} | {result['outcomes'].get(key, 0)} |")
    lines += ['', '部分解决不计作完整成功；合理拒答单独统计。潜在操作风险不等同已确认的严重错误，也不能忽略。当前没有足够证据由此报告“零严重错误率”。', '',
              '| 题号 | 用户任务结果 | 错误影响 | 判断与保留问题 |', '|---|---|---|---|']
    for row in result['rows']:
        lines.append(f"| {row['case_id']} | {OUTCOMES[row['outcome']]} | {row['error_impact']} | {cell(row['reason'])} {cell(row['unresolved_or_flaw'])} |")
    lines += ['', f"待补充审核：{len(result['pending'])}条。报告重算模型请求0次。", '',
              '严格证据审核仍为：2完整有据回答、1正确拒答、2安全降级、5未通过。该口径检查全部文字的支持关系，不能等同于5次严重答错。', '',
              '两条线同时使用：任务是否解决决定用户价值；证据/错误影响决定哪些地方需要修复。', '',
              '## 重算', '', '```powershell', 'python -m docpilot task-score', 'python -m docpilot task-report', '```', '',
              '审核文件SHA256：`'+result['task_reviews_sha256']+'`。',
              '原批次SHA256：`'+result['batch_sha256']+'`。', '']
    markdown = '\n'.join(lines)
    if output:
        destination = Path(output)
        if not destination.is_absolute():
            destination = ROOT/destination
        destination = destination.resolve()
        if destination.suffix != '.md' or not any(destination.is_relative_to((ROOT/d).resolve()) for d in ('docs', 'runs')):
            raise ValueError('Task report must be a .md within docs/ or runs/')
        from .distribution import reject_secrets
        reject_secrets(markdown.encode())
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(markdown, encoding='utf-8')
    return markdown
