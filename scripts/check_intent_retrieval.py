"""Reproduce the intent-ranking ablation against saved development evidence; no API."""
import json
import sys
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from docpilot.service import Assistant
from docpilot.corpus import VERSION
from docpilot.prospective import source_audit,evidence_hits
from docpilot.ranking import rerank
from docpilot.rewrite import retrieve
from docpilot.review import state,evidence_metrics,digest


def check():
    searcher=Assistant().searcher_for('hybrid_bilingual')
    audit,sha=source_audit();gold={x['case_id']:x for x in audit['rows']}
    cases=[json.loads(x) for x in (ROOT/'evaluation/quality_cases_v1.jsonl').read_text(encoding='utf-8').splitlines() if x.strip()]
    rows=[]
    for case in cases:
        if case['split']!='prospective_test':continue
        trials={}
        for mode in ('baseline','lexical_only','intent_tiebreak'):
            with patch('docpilot.bilingual.INTENTS',{}) if mode=='baseline' else nullcontext():
                result=searcher.search(case['query'],VERSION,k=40)
                if mode=='lexical_only':result.get('lexical_expansion',{})['context_terms']=[]
                result=rerank(result,case['query'])
                trials[mode]={'evidence':evidence_hits(result,gold[case['id']],audit),
                              'top5_ids':[c['id'] for c in result['results']]}
        rows.append({'case_id':case['id'],'trials':trials})
    tasks,annotations=state();regression=[]
    for task in tasks['tasks']:
        annotation=annotations['annotations'].get(task['id'])
        if not annotation or not annotation.get('approved') or not annotation.get('answerable'):continue
        variants={}
        for mode in ('baseline','intent_tiebreak'):
            with patch('docpilot.bilingual.INTENTS',{}) if mode=='baseline' else nullcontext():
                result=retrieve(searcher,task['query'],VERSION,{},allow_network=False,term_rerank=True)
                variants[mode]=evidence_metrics(result['results'],annotation['evidence'])
        regression.append({'case_id':task['id'],'variants':variants})
    return {'type':'development_retrieval_ablation','api_calls':0,'not_heldout':True,'generation_retested':False,
            'source_audit_sha256':sha,'code_sha256':{p:digest(ROOT/p) for p in ('docpilot/bilingual.py','docpilot/ranking.py')},
            'summary':{mode:{'hit_points':sum(r['trials'][mode]['evidence']['hit_points'] for r in rows),
                             'eligible_points':sum(r['trials'][mode]['evidence']['eligible_points'] for r in rows)}
                       for mode in ('baseline','lexical_only','intent_tiebreak')},
            'rows':rows,'earlier_development_regression':regression}


if __name__=='__main__':
    print(json.dumps(check(),ensure_ascii=True,indent=2))
