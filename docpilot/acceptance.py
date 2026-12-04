"""Explicit bounded answer acceptance runs; defaults to offline planning."""
import json
from datetime import datetime, timezone
from .corpus import ROOT
from .review import digest, write
from .service import Assistant
from .answering import PROMPT_VERSION

CASES = ROOT/'evaluation/answer_cases.jsonl'


def cases():
    return [json.loads(line) for line in CASES.read_text(encoding='utf-8').splitlines() if line.strip()]


def run(case_ids, generate=False, max_calls=3, read_context=False):
    bank = {c['id']: c for c in cases()}
    if not case_ids or len(set(case_ids)) != len(case_ids) or any(i not in bank for i in case_ids):
        raise ValueError('验收题号缺失、重复或不存在')
    if not 1 <= max_calls <= 3 or len(case_ids) > max_calls:
        raise ValueError('单批最多3题，每题最多尝试生成1次；请选择足够的max-calls预算')
    output = {'created_at': datetime.now(timezone.utc).isoformat(), 'cases_sha256': digest(CASES),
              'split': 'development_acceptance', 'not_heldout': True,
              'prompt_version': PROMPT_VERSION, 'generation_enabled': generate,
              'read_context': read_context,
              'max_calls': max_calls, 'model_calls': 0, 'rows': []}
    if not generate:
        output['plan'] = [{k: bank[i][k] for k in ('id', 'query', 'backend')} for i in case_ids]
        return output
    assistant = Assistant()
    for case_id in case_ids:
        case = bank[case_id]
        result = assistant.ask(case['query'], backend=case['backend'], generate=True, rewrite=False, read_context=read_context)
        output['model_calls'] += result['model_calls']
        output['rows'].append({'case_id': case_id, 'run_id': result['run_id'],
                               'run_sha256': digest(ROOT/'runs'/(result['run_id']+'.json')),
                               'status': result['status'], 'usage': result['usage'],
                               'elapsed_seconds': result['elapsed_seconds'],
                               'semantic_review': 'pending'})
        print(json.dumps({'case_id': case_id, 'status': result['status'], 'run_id': result['run_id']}, ensure_ascii=False), flush=True)
    folder = ROOT/'runs/answer_acceptance'
    name = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'.json'
    write(folder/name, output)
    write(folder/'latest.json', output)
    return output
