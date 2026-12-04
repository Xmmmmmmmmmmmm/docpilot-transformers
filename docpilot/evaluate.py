"""Development comparison. Evaluation NEVER makes model requests."""
import hashlib
import json
import time
from pathlib import Path
from .corpus import ROOT, VERSION
from .retrieval import Searcher
from .rewrite import retrieve
from .service import settings


def evaluate(cases_path="evaluation/dev.jsonl", include_vector=False):
    path = Path(cases_path)
    if not path.is_absolute():
        path = ROOT / path
    raw = path.read_bytes()
    cases = [json.loads(line) for line in raw.decode('utf-8').splitlines() if line.strip()]
    searcher = Searcher()
    config = settings()
    report = {"split": "development", "dataset": path.name, "dataset_sha256": hashlib.sha256(raw).hexdigest(),
              "model_calls": 0, "model": config['DOCPILOT_MODEL'], "version": VERSION,
              "metric": "expected_file_hit_at_5", "not_answer_accuracy": True,
              "warning": "Author-written development cases. File-level labels only. Cached rewrite coverage and fallback are explicit. No-answer cases require manual review. No held-out test results.", "variants": {}}
    modes = ['bm25', 'bm25_glossary', 'cached_rewrite']
    vector = None
    if include_vector:
        from .vector import VectorSearcher, HybridSearcher
        vector = VectorSearcher(searcher.chunks)
        hybrid = HybridSearcher(searcher, vector)
        modes += ['vector', 'hybrid_rrf']
        report['embedding'] = vector.meta
        report['timing_note'] = 'Sequential CPU run. Vector first query includes cold model loading; later query vectors may hit in-memory cache. Timings are not a controlled latency benchmark.'
    for mode in modes:
        rows = []
        for case in cases:
            started = time.perf_counter()
            selected = vector if mode == 'vector' else hybrid if mode == 'hybrid_rrf' else searcher
            r = retrieve(selected, case['query'], VERSION, config, rewrite=mode == 'cached_rewrite',
                         allow_network=False, expand=mode != 'bm25')
            expected = case.get('expected_file')
            hit = any(c['path'].endswith('/' + expected) for c in r['results']) if expected else None
            rows.append({'id': case['id'], 'query': case['query'], 'hit': hit,
                         'requires_manual_review': not bool(expected), 'elapsed_seconds': round(time.perf_counter()-started, 4),
                         'rewrite_status': r['rewrite']['status'], 'retrieval_query': r['retrieval_query'],
                         'retrieved': [{'id': c['id'], 'path': c['path'], 'start': c['start'], 'end': c['end']} for c in r['results']]})
        report['variants'][mode] = {'hits': sum(row['hit'] is True for row in rows),
                                    'scored_total': sum(row['hit'] is not None for row in rows),
                                    'manual_review_count': sum(row['requires_manual_review'] for row in rows),
                                    'cache_hit_count': sum(row['rewrite_status'] == 'cached' for row in rows),
                                    'cache_miss_count': sum(row['rewrite_status'] == 'cache_miss' for row in rows), 'rows': rows}
    run_dir = ROOT / "runs"
    run_dir.mkdir(exist_ok=True)
    suffix = '_vector_comparison.json' if include_vector else '_retrieval.json'
    (run_dir / (path.stem + suffix)).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report
