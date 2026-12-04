"""Reproduce the frozen three-case context comparison without any API request."""
import json
from .corpus import ROOT
from .acceptance import CASES, cases
from .review import digest, write
from .history import load_run
from .answer_review import REVIEWS, validate_review


def compare_context():
    plan_path, batch_path = ROOT/'runs/context_plan.json', ROOT/'runs/context_batch.json'
    plan, batch = (json.loads(p.read_text(encoding='utf-8')) for p in (plan_path,batch_path))
    if plan['cases_sha256'] != digest(CASES) or batch['cases_sha256'] != digest(CASES):
        raise ValueError('题集变化，不能沿用已冻结的实验')
    if not batch.get('read_context'):
        raise ValueError('实验批次未启用补读')
    bank = {c['id']: c for c in cases()}
    reviews_file = json.loads(REVIEWS.read_text(encoding='utf-8'))
    if reviews_file['cases_sha256'] != digest(CASES):
        raise ValueError('审核对应其他题集')
    reviews = {r['run_id']: r for r in reviews_file['reviews'] if r.get('approved')}
    rows, total_calls, total_tokens = [], 0, 0
    for basis in plan['rows']:
        new_record = next(r for r in batch['rows'] if r['case_id'] == basis['case_id'])
        old, new = load_run(basis['baseline_run_id']), load_run(new_record['run_id'])
        if basis['baseline_sha256'] != digest(ROOT/'runs'/(old['run_id']+'.json')) or new_record['run_sha256'] != digest(ROOT/'runs'/(new['run_id']+'.json')):
            raise ValueError('实验运行内容已变化')
        before_review, after_review = reviews[old['run_id']], reviews[new['run_id']]
        for r,result in ((before_review,old),(after_review,new)):
            validate_review(r,bank[basis['case_id']],result)
        context = new['context_read']
        base_count = len(old['results'])
        same_base = [(c['id'],c['text']) for c in old['results']] == [(c['id'],c['text']) for c in new['results'][:base_count]]
        same_prompt = old.get('generation_prompt_version') == new.get('generation_prompt_version')
        same_model = old['model'] == new['model']
        if not same_base or not same_prompt or not same_model:
            raise ValueError('模型、提示或原始证据变化，不能标记为只改变补读的对照')
        total_calls += new['model_calls']
        total_tokens += (new.get('usage') or {}).get('total_tokens',0)
        rows.append({'case_id':basis['case_id'],'before_run_id':old['run_id'],'after_run_id':new['run_id'],
                     'same_base_evidence':same_base,'same_prompt':same_prompt,'same_model':same_model,
                     'before_pass':before_review['task_pass'],'after_pass':after_review['task_pass'],
                     'added_ids':context['added_ids'],
                     'added_ids_cited':[i for i in context['added_ids'] if i in new['citations']],
                     'added_chars':context['added_chars'],'local_read_seconds':context['elapsed_seconds'],
                     'before_seconds':old['elapsed_seconds'],'after_seconds':new['elapsed_seconds'],
                     'before_usage':old['usage'],'after_usage':new['usage'],'review_note':after_review['notes']})
    output = {'api_calls_in_this_report':0,'generation_attempts_in_frozen_batch':total_calls,
              'batch_total_tokens':total_tokens,'not_heldout':True,'policy':plan['policy'],
              'plan_sha256':digest(plan_path),'batch_sha256':digest(batch_path),'reviews_sha256':digest(REVIEWS),
              'warning':'Single historical baseline and one new stochastic generation per case; assistant-assisted review, not independent test accuracy.',
              'rows':rows}
    write(ROOT/'runs/context_comparison.json',output)
    lines=['# API定义补读对照', '',
           '固定模型、grounded-claims-v2提示和原五条有序证据，仅按已命中的API区域增加开头定义。没有题号、文件名或答案路由。', '',
           '每题只有一次历史基线和一次新生成；助手辅助审核，不是独立人工评测，不推断稳定提升。', '',
           '| 题目 | 原流程 | 补读后 | 新增片段数 | 新增片段是否被引用 |', '|---|---|---|---|---|']
    for r in rows:
        lines.append(f"| {r['case_id']} | {'通过' if r['before_pass'] else '未通过'} | {'通过' if r['after_pass'] else '未通过'} | {len(r['added_ids'])} | {'是' if r['added_ids_cited'] else '否'} |")
    lines+=['', '## 结论与处理', '',
            '采样题的完整组合条件已进入上下文并被引用；回答增加了num_beams=1限定，但首句仍保留不带条件的贪心表述，整体存在歧义，严格审核仍不通过。', '',
            '因此补读原文的工程能力已实现，但不能宣称修复了回答准确性。本轮没有观察到任务通过数改善；保持为CLI/HTTP显式实验选项，不自动开启，不增加日常网页开关。', '',
            '填充截断与密码拒答本批维持通过；三题结果不足以证明没有其他回归。', '',
            '## 边界与成本', '',
            '- 最多补两条完整片段、合计5000字符；保留原五条顺序。原文hash、版本、提交、行范围和清洗结果均核验。',
            '- 仅从已导入raw目录读文件；失败、超预算或已存在时回退，不联网下载、不执行源码。',
            f'- 本批新增{total_calls}次生成尝试，实际usage合计{total_tokens} tokens；补读步骤自身0次模型调用，但增加上下文可能增加生成请求的输入用量。', '',
            '## 逐题记录', '']
    for r in rows:
        lines += [f"### {r['case_id']}", '',
                  f"- 前：http://127.0.0.1:8765/?run={r['before_run_id']}",
                  f"- 后：http://127.0.0.1:8765/?run={r['after_run_id']}",
                  f"- 新增ID：{', '.join(r['added_ids']) or '无'}；补读耗时{r['local_read_seconds']}秒。",
                  f"- 判断：{r['review_note']}", '']
    lines += ['## 下一步', '',
              '先离线检查如何组织相互补充/存在简化差异的证据；下一轮应对照“只补读”与“优先使用完整条件并显式核对结论”的流程。不能将追加引用当成条件已被正确整合。', '',
              '原报告保留失败标签。重算：python -m docpilot compare-context，不调用模型。', '']
    (ROOT/'docs/CONTEXT_EXPERIMENT.md').write_text('\n'.join(lines),encoding='utf-8')
    return {'api_calls':0,'generation_attempts_in_frozen_batch':total_calls,'batch_total_tokens':total_tokens,
            'before_passed':sum(r['before_pass'] for r in rows),'after_passed':sum(r['after_pass'] for r in rows),
            'reviewed_cases':len(rows),'report':'docs/CONTEXT_EXPERIMENT.md'}
