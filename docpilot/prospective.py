"""Supplemental source audit for frozen prospective cases; never used by serving."""
import hashlib
import json
from .corpus import ROOT
from .review import digest


def source_audit():
    path=ROOT/'evaluation/prospective_evidence_v1.json'
    audit=json.loads(path.read_text(encoding='utf-8'))
    protocol=json.loads((ROOT/'evaluation/quality_protocol_v1.json').read_text(encoding='utf-8'))
    if audit['protocol_sha256']!=digest(ROOT/'evaluation/quality_protocol_v1.json') or audit['cases_sha256']!=digest(ROOT/'evaluation/quality_cases_v1.jsonl'):
        raise ValueError('Prospective source audit protocol changed')
    if audit['corpus_sha256']!=protocol['corpus_sha256']:
        raise ValueError('Prospective source audit corpus changed')
    manifest=json.loads((ROOT/'data/manifest.json').read_text(encoding='utf-8'))
    if (audit['version'],audit['revision'])!=(manifest['version'],manifest['revision']):
        raise ValueError('Source audit version/revision changed')
    files={f['path']:f for f in manifest['files']};cache={}
    bank={c['id']:c for c in (json.loads(line) for line in (ROOT/'evaluation/quality_cases_v1.jsonl').read_text(encoding='utf-8').splitlines() if line.strip()) if c['split']=='prospective_test'}
    if len(audit['rows'])!=len(bank) or {c['case_id'] for c in audit['rows']}!=set(bank):
        raise ValueError('Source audit must cover every prospective case once')
    for case in audit['rows']:
        expected=bank[case['case_id']]
        if case['expected_behavior']!=expected['expected_behavior'] or len(case['points'])!=len(expected['required_points']) or {p['id'] for p in case['points']}!={p['id'] for p in expected['required_points']}:
            raise ValueError('Source audit requirements differ')
        for point in case['points']:
            availability=point['availability'];groups=point['acceptable_groups']
            if availability not in ('available','partial','unavailable','out_of_scope') or not point.get('note'):
                raise ValueError('Invalid source availability')
            if not isinstance(groups,list) or bool(groups)!=(availability in ('available','partial')):
                raise ValueError('Evidence availability and groups disagree')
            for group in groups:
                if not isinstance(group,list) or not group:raise ValueError('Empty evidence alternative')
                for span in group:
                    file=files.get(span['path'])
                    if file is None:raise ValueError('Source audit references a non-imported file')
                    if span['path'] not in cache:
                        local=(ROOT/file['local']).resolve()
                        if not local.is_relative_to((ROOT/'data/raw').resolve()) or digest(local)!=file['sha256']:
                            raise ValueError('Source audit raw file identity failed')
                        cache[span['path']]=local.read_text(encoding='utf-8').splitlines()
                    lines=cache[span['path']];start,end=span['start'],span['end']
                    if type(start) is not int or type(end) is not int or not 1<=start<=end<=len(lines):
                        raise ValueError('Invalid source audit line range')
                    text_hash=hashlib.sha256('\n'.join(lines[start-1:end]).encode()).hexdigest()
                    if span['source_sha256']!=file['sha256'] or span['text_sha256']!=text_hash:
                        raise ValueError('Source audit span identity changed')
    return audit,digest(path)


def evidence_hits(result,case,audit):
    candidates=[s for s in result['results'][:5] if s.get('version')==audit['version'] and s.get('revision')==audit['revision']]
    rows=[]
    for point in case['points']:
        groups=point['acceptable_groups']
        hit=any(all(any(s['path']==span['path'] and s['start']<=span['start']<=span['end']<=s['end'] for s in candidates)
                    for span in group) for group in groups) if groups else None
        rows.append({'point_id':point['id'],'availability':point['availability'],'hit':hit})
    return {'eligible_points':sum(r['hit'] is not None for r in rows),
            'hit_points':sum(r['hit'] is True for r in rows),'rows':rows}
