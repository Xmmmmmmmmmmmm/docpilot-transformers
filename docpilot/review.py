"""Human evidence annotation and offline scoring. Never calls any model."""
import hashlib
import json
import os
import threading
from datetime import datetime, timezone
from .corpus import ROOT, DATA

TASKS = DATA / 'review_tasks.json'
ANNOTATIONS = ROOT / 'evaluation' / 'review_annotations.json'
LOCK = threading.Lock()


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix('.tmp.json')
    temp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(temp, path)


def prepare():
    report_path = ROOT / 'runs' / 'dev_v2_vector_comparison.json'
    report = read(report_path)
    dataset = ROOT / 'evaluation' / 'dev_v2.jsonl'
    if report['dataset_sha256'] != digest(dataset) or report['embedding']['corpus_sha256'] != digest(DATA / 'index.json'):
        raise ValueError('评测报告已过期，请重新 eval --cases evaluation/dev_v2.jsonl --vector')
    chunks = {c['id']: c for c in read(DATA / 'index.json')}
    cases = [json.loads(line) for line in dataset.read_text(encoding='utf-8').splitlines() if line.strip()]
    tasks = []
    for i, case in enumerate(cases):
        candidates = {}
        for mode in ('bm25_glossary', 'vector', 'hybrid_rrf'):
            row = report['variants'][mode]['rows'][i]
            if row['id'] != case['id']:
                raise ValueError('报告题目顺序不匹配')
            candidates[mode] = [chunks[c['id']] for c in row['retrieved']]
        # A navigation hint, NOT a gold answer. Reviewers may select any source.
        expected = case.get('expected_file')
        suggested = next((c['path'] for c in chunks.values() if expected and c['path'].endswith('/' + expected)), None)
        tasks.append({'id': case['id'], 'query': case['query'], 'suggested_source': suggested, 'candidates': candidates})
    identity = {'dataset_sha256': digest(dataset), 'corpus_sha256': digest(DATA / 'index.json')}
    with LOCK:
        if ANNOTATIONS.exists() and read(ANNOTATIONS)['identity'] != identity:
            raise ValueError('已有审核对应其他语料或题目；请先另存旧审核，再显式迁移，不能覆盖。')
        write(TASKS, {'identity': identity, 'retrieval_report_sha256': digest(report_path),
                      'embedding': report['embedding'], 'tasks': tasks})
        if not ANNOTATIONS.exists():
            write(ANNOTATIONS, {'identity': identity, 'annotations': {}})
    return {'tasks': len(tasks), 'api_calls': 0, 'approved': len([a for a in read(ANNOTATIONS)['annotations'].values() if a['approved']])}


def state():
    if not TASKS.exists():
        raise ValueError('请先运行 python -m docpilot prepare-review')
    tasks, saved = read(TASKS), read(ANNOTATIONS)
    if tasks['identity'] != saved['identity'] or tasks['identity']['corpus_sha256'] != digest(DATA / 'index.json'):
        raise ValueError('语料或审核身份变化，请重新准备，禁止使用旧审核评分。')
    if tasks['identity']['dataset_sha256'] != digest(ROOT / 'evaluation/dev_v2.jsonl'):
        raise ValueError('开发题已变化，不能使用旧审核。')
    return tasks, saved


def sources():
    manifest = read(DATA / 'manifest.json')
    result = []
    for item in manifest['files']:
        text = source(item['path'])
        result.append({'path': item['path'], 'lines': len(text['lines'])})
    return result


def source(path):
    manifest = read(DATA / 'manifest.json')
    item = next((i for i in manifest['files'] if i['path'] == path), None)
    if item is None:
        raise ValueError('只能读取已导入的官方文档')
    local = ROOT / item['local']
    if digest(local) != item['sha256']:
        raise ValueError('原文校验失败，请恢复固定快照')
    return {'path': path, 'lines': local.read_text(encoding='utf-8').splitlines()}


def validate(annotation, line_counts):
    if type(annotation.get('approved')) is not bool or type(annotation.get('answerable')) is not bool:
        raise ValueError('approved 和 answerable 必须为布尔值')
    for key in ('reviewer', 'answer_points', 'notes'):
        if not isinstance(annotation.get(key, ''), str) or len(annotation.get(key, '')) > 4000:
            raise ValueError('审核文字格式错误或过长')
    evidence = annotation.get('evidence')
    if not isinstance(evidence, list) or len(evidence) > 20:
        raise ValueError('证据必须为最多20项的列表')
    for e in evidence:
        if not isinstance(e, dict) or e.get('path') not in line_counts:
            raise ValueError('证据路径未导入')
        if type(e.get('start')) is not int or type(e.get('end')) is not int or not 1 <= e['start'] <= e['end'] <= line_counts[e['path']]:
            raise ValueError('证据行号越界或格式错误')
    if annotation['approved']:
        if not annotation.get('reviewer', '').strip():
            raise ValueError('审核通过前请填写审核人')
        if annotation['answerable'] and (not evidence or not annotation.get('answer_points', '').strip()):
            raise ValueError('可回答题需要原文证据和答案要点')
        if not annotation['answerable'] and (evidence or not annotation.get('notes', '').strip()):
            raise ValueError('无答案题请清空证据并说明原因')


def save(payload):
    with LOCK:
        tasks, saved = state()
        if payload.get('identity') != tasks['identity']:
            raise ValueError('页面数据已过期，请刷新后审核')
        if payload.get('id') not in {t['id'] for t in tasks['tasks']}:
            raise ValueError('题目不存在')
        data = {k: payload.get(k, '' if k in ('reviewer','answer_points','notes') else [])
                for k in ('approved','answerable','reviewer','answer_points','notes','evidence')}
        validate(data, {s['path']: s['lines'] for s in sources()})
        data['updated_at'] = datetime.now(timezone.utc).isoformat()
        saved['annotations'][payload['id']] = data
        write(ANNOTATIONS, saved)
    return {'saved': payload['id'], 'approved': data['approved']}


def evidence_metrics(retrieved, evidence):
    # A hit must contain the complete approved line range, not merely its file.
    matched = [any(r['path'] == e['path'] and r['start'] <= e['start'] and r['end'] >= e['end'] for r in retrieved[:5]) for e in evidence]
    return {'any_evidence_hit_at_5': any(matched), 'evidence_recall_at_5': sum(matched)/len(matched)}


def score():
    tasks, saved = state()
    output = {'identity': tasks['identity'], 'split': 'development_approved_review', 'api_calls': 0,
              'retrieval_report_sha256': tasks.get('retrieval_report_sha256'), 'embedding': tasks.get('embedding'),
              'total': len(tasks['tasks']), 'approved': 0, 'unanswerable': 0, 'scored_answerable': 0,
              'reviewer_counts': {},
              'warning': 'Only explicitly approved annotations are scored. This measures retrieval evidence, NOT answer accuracy or claim support.', 'variants': {}}
    for mode in ('bm25_glossary','vector','hybrid_rrf'):
        output['variants'][mode] = {'rows': []}
    line_counts = {s['path']: s['lines'] for s in sources()}
    for task in tasks['tasks']:
        annotation = saved['annotations'].get(task['id'])
        if not annotation or not annotation['approved']:
            continue
        validate(annotation, line_counts)
        output['approved'] += 1
        reviewer = annotation['reviewer']
        output['reviewer_counts'][reviewer] = output['reviewer_counts'].get(reviewer, 0) + 1
        if not annotation['answerable']:
            output['unanswerable'] += 1
            continue
        output['scored_answerable'] += 1
        for mode, items in task['candidates'].items():
            output['variants'][mode]['rows'].append({'id': task['id'], 'reviewer': annotation['reviewer'],
                                                    **evidence_metrics(items, annotation['evidence'])})
    output['pending'] = output['total'] - output['approved']
    for item in output['variants'].values():
        rows = item['rows']
        item['any_evidence_hit_at_5'] = sum(r['any_evidence_hit_at_5'] for r in rows)/len(rows) if rows else None
        item['mean_evidence_recall_at_5'] = sum(r['evidence_recall_at_5'] for r in rows)/len(rows) if rows else None
    write(ROOT/'runs'/'approved_evidence_scores.json', output)
    return output
