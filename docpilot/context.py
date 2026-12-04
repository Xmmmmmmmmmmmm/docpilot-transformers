"""Bounded fixed workflow: read introductions of already-hit imported API regions.

Not an agent: no LLM planning, no new search, no file-name/query routing.
"""
import hashlib
import json
import time
from .corpus import ROOT, DATA, split_markdown

POLICY = 'api_region_intro_v1'
MAX_ADDITIONS = 2
MAX_CHARS = 5000


def supplement(result, chunks):
    started = time.perf_counter()
    originals = result['results']
    meta = {'enabled': True, 'policy': POLICY, 'status': 'skipped', 'added_ids': [],
            'base_ids': [c['id'] for c in originals], 'reads': [], 'warnings': [],
            'max_additions': MAX_ADDITIONS, 'max_chars': MAX_CHARS, 'added_chars': 0, 'model_calls': 0}
    try:
        manifest = json.loads((DATA/'manifest.json').read_text(encoding='utf-8'))
        if manifest['version'] != result['version']:
            raise ValueError('manifest_version_mismatch')
        imported = {f['path']: f for f in manifest['files']}
        added, visited = [], set()
        existing = set(meta['base_ids'])
        for hit in originals:
            if len(added) >= MAX_ADDITIONS:
                break
            item = imported.get(hit['path'])
            if not item or item.get('source_kind') != 'api_source_reference':
                continue
            if hit['version'] != manifest['version'] or hit['revision'] != manifest['revision']:
                meta['warnings'].append('hit_identity_mismatch')
                continue
            for region in item.get('regions', []):
                if len(added) >= MAX_ADDITIONS:
                    break
                if not region['start'] <= hit['start'] <= hit['end'] <= region['end']:
                    continue
                key = (hit['path'], region['start'], region['end'])
                if key in visited:
                    continue
                visited.add(key)
                candidates = [c for c in chunks if c['path'] == hit['path']
                              and c['version'] == manifest['version'] and c['revision'] == manifest['revision']
                              and region['start'] <= c['start'] <= c['end'] <= region['end']]
                if not candidates:
                    continue
                intro = min(candidates, key=lambda c: (c['start'], c['end'], c['id']))
                if intro['id'] in existing:
                    continue
                if meta['added_chars'] + len(intro['text']) > MAX_CHARS:
                    meta['warnings'].append('context_budget_exceeded')
                    continue  # Never truncate a fragment to meet the budget.
                raw_path = (ROOT/item['local']).resolve()
                if not raw_path.is_relative_to((DATA/'raw').resolve()):
                    meta['warnings'].append('source_path_rejected')
                    continue
                raw = raw_path.read_bytes()
                if hashlib.sha256(raw).hexdigest() != item['sha256']:
                    meta['warnings'].append('source_hash_mismatch')
                    continue
                lines = raw.decode('utf-8').splitlines()
                if not 1 <= intro['start'] <= intro['end'] <= len(lines):
                    meta['warnings'].append('source_span_invalid')
                    continue
                # Reuse the exact corpus cleaner: API docstrings also contain MDX tags.
                _, verified = split_markdown('\n'.join(lines[region['start']-1:region['end']]))
                if not any(start+region['start']-1 == intro['start'] and end+region['start']-1 == intro['end']
                           and text == intro['text'] for start,end,_,text in verified):
                    meta['warnings'].append('source_text_mismatch')
                    continue
                added.append({**intro, 'retrieval_origin': 'api_region_introduction', 'context_parent_id': hit['id']})
                existing.add(intro['id'])
                meta['added_ids'].append(intro['id'])
                meta['added_chars'] += len(intro['text'])
                meta['reads'].append({'path': hit['path'], 'source_sha256': item['sha256'],
                                      'start': intro['start'], 'end': intro['end'], 'id': intro['id']})
        meta['status'] = 'applied' if added else 'skipped'
    except (OSError, ValueError, KeyError, TypeError, UnicodeError):
        added = []
        meta.update(status='failed', added_ids=[], reads=[], added_chars=0)
        meta['warnings'].append('context_unavailable')
    meta['elapsed_seconds'] = round(time.perf_counter()-started, 4)
    return {**result, 'results': originals + added, 'context_read': meta,
            'mode': result['mode'] + '_context'}
