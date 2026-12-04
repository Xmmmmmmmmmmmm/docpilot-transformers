"""Explicit, snapshotted corpus expansion. Downloaded Python is parsed, not run."""
import ast
import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from .corpus import ROOT, DATA, build

PROFILE = 'expanded-guides-api-v1'
GUIDES = ['generation_strategies','generation_features','cache_explanation','kv_cache','chat_extras',
          'chat_templating_writing','training','trainer','peft','quantization/overview','quantization/bitsandbytes',
          'perf_infer_gpu_one','perf_infer_cpu','perf_train_gpu_one','model_memory_anatomy','processors',
          'image_processors','backbones','run_scripts','debugging']
ARTIFACTS = ['data/manifest.json','data/index.json','data/review_tasks.json',
             'data/vectors/index.npz','data/vectors/manifest.json',
             'evaluation/review_annotations.json','runs/dev_v2_vector_comparison.json',
             'runs/approved_evidence_scores.json','runs/development_analysis.json',
             'docs/DEVELOPMENT_ANALYSIS.md']


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def stage():
    from concurrent.futures import ThreadPoolExecutor
    from .corpus import get
    revision=read(DATA/'manifest.json')['revision']
    folder=DATA/'staged_sources/20261130'
    paths=['docs/source/en/'+name+'.md' for name in GUIDES]+[
        'src/transformers/generation/configuration_utils.py','src/transformers/tokenization_utils_base.py',
        'src/transformers/modeling_utils.py']
    def download(path):
        local=folder/path;local.parent.mkdir(parents=True,exist_ok=True)
        if not local.exists():local.write_bytes(get(f'https://raw.githubusercontent.com/huggingface/transformers/{revision}/{path}'))
        return {'path':path,'sha256':digest(local),'bytes':local.stat().st_size}
    records=list(ThreadPoolExecutor(max_workers=4).map(download,paths))
    folder.mkdir(parents=True,exist_ok=True)
    (folder/'expanded_guides.json').write_text(json.dumps({'revision':revision,'files':[r for r in records if r['path'].startswith('docs/')]},indent=2),encoding='utf-8')
    (folder/'expanded_all_sources.json').write_text(json.dumps({'revision':revision,'files':records},indent=2),encoding='utf-8')
    return {'staged_files':len(records),'bytes':sum(r['bytes'] for r in records),'imported':False}


def acceptance():
    from .service import Assistant
    assistant = Assistant()
    cases = [json.loads(line) for line in (ROOT/'evaluation/user_acceptance_20261130.jsonl').read_text(encoding='utf-8').splitlines()]
    rows = []
    for case in cases:
        variants = {}
        for mode in ('bm25','vector','hybrid'):
            r = assistant.ask(case['query'], backend=mode)
            variants[mode] = [{k:c[k] for k in ('id','path','start','end','score')} for c in r['results']]
        rows.append({'id':case['id'],'query':case['query'],'results':variants})
    return {'corpus_sha256':digest(DATA/'index.json'),'api_calls':0,'unscored_acceptance_candidates':True,'rows':rows}


def source_regions(path):
    text = path.read_text(encoding='utf-8')
    tree = ast.parse(text)  # Never import or execute upstream Python.
    regions = []
    for node in tree.body:
        if isinstance(node,ast.ClassDef) and node.name=='GenerationConfig':
            doc = node.body[0]
            regions.append({'start':doc.lineno,'end':doc.end_lineno,'title':'GenerationConfig parameter documentation'})
        if isinstance(node,ast.Assign) and isinstance(node.value,ast.Constant) and isinstance(node.value.value,str) and 'return_offsets_mapping' in node.value.value:
            regions.append({'start':node.lineno,'end':node.end_lineno,'title':'Tokenizer return_offsets_mapping and tokenization arguments'})
        if isinstance(node,ast.ClassDef) and node.name in ('PreTrainedTokenizerBase','PreTrainedModel'):
            for fn in node.body:
                if isinstance(fn,ast.FunctionDef) and fn.name in ('_get_padding_truncation_strategies','to'):
                    regions.append({'start':fn.lineno,'end':fn.end_lineno,'title':node.name+'.'+fn.name+' source reference'})
    if not regions:
        raise ValueError('No selected documentation regions found: '+str(path))
    return regions


def expand():
    old = read(DATA/'manifest.json')
    if old.get('profile')==PROFILE:
        return {'status':'already_expanded','profile':PROFILE}
    staging = DATA/'staged_sources/20261130'
    guides = read(staging/'expanded_guides.json')
    if guides['revision']!=old['revision']:
        raise ValueError('Staged sources use a different upstream revision')
    annotations = read(ROOT/'evaluation/review_annotations.json')
    if annotations['identity']['corpus_sha256']!=digest(DATA/'index.json'):
        raise ValueError('Old annotation identity is stale; expansion aborted')
    for item in old['files']:
        if digest(ROOT/item['local'])!=item['sha256']:
            raise ValueError('Existing source changed; expansion aborted')
    snapshot = DATA/'snapshots'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ_baseline10')
    snapshot.mkdir(parents=True)
    copied = []
    for relative in ARTIFACTS:
        source = ROOT/relative
        if source.exists():
            target=snapshot/relative;target.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(source,target);copied.append(relative)
    before = acceptance()
    (snapshot/'acceptance_before.json').write_text(json.dumps(before,ensure_ascii=False,indent=2),encoding='utf-8')
    new = {**old,'profile':PROFILE,'expanded_at':datetime.now(timezone.utc).isoformat(),'files':list(old['files'])}
    try:
        records = [r['path'] for r in guides['files']] + [
            'src/transformers/generation/configuration_utils.py',
            'src/transformers/tokenization_utils_base.py','src/transformers/modeling_utils.py']
        for path in records:
            staged=staging/path
            all_sources=read(staging/'expanded_all_sources.json')
            if digest(staged)!=next(r['sha256'] for r in all_sources['files'] if r['path']==path):
                raise ValueError('Staged source hash mismatch')
            if path.startswith('docs/'):
                expected=next(r['sha256'] for r in guides['files'] if r['path']==path)
                if digest(staged)!=expected:raise ValueError('Staged guide integrity failure')
            target=DATA/'raw'/old['revision']/path
            target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(staged,target)
            item={'path':path,'local':str(target.relative_to(ROOT)),'sha256':digest(target),
                  'download_url':f"https://raw.githubusercontent.com/huggingface/transformers/{old['revision']}/{path}",
                  'source_kind':'guide' if path.startswith('docs/') else 'api_source_reference'}
            if path.endswith('.py'):item['regions']=source_regions(target)
            new['files'].append(item)
        (DATA/'manifest.json').write_text(json.dumps(new,indent=2),encoding='utf-8')
        chunks=build()
        from .vector import build_vectors, encoder
        vectors=build_vectors()
        from .evaluate import evaluate
        evaluate('evaluation/dev_v2.jsonl',include_vector=True)
        # Existing positive labels refer to unchanged original files and lines.
        # No-answer offset_mapping label must be re-reviewed after new coverage.
        old_identity=dict(annotations['identity'])
        annotations['identity']['corpus_sha256']=digest(DATA/'index.json')
        if 'v2-17' in annotations['annotations']:
            a=annotations['annotations']['v2-17'];a['approved']=False
            a['answerable']=True
            a['answer_points']='使用fast tokenizer并设置return_offsets_mapping=True，可返回每个token对应的字符起止位置(char_start,char_end)；Python慢分词器不支持该功能。此为新来源草稿，待复核。'
            a['evidence']=[{'path':'src/transformers/tokenization_utils_base.py','start':1294,'end':1298}]
            a['notes']+=' 新语料加入Tokenizer参数说明，此旧结论已退回草稿，等待重新核验。'
        (ROOT/'evaluation/review_annotations.json').write_text(json.dumps(annotations,ensure_ascii=False,indent=2),encoding='utf-8')
        from .review import prepare, score
        prepare();score()
        after=acceptance()
        (ROOT/'runs/acceptance_expanded.json').write_text(json.dumps(after,ensure_ascii=False,indent=2),encoding='utf-8')
        migration={'from_identity':old_identity,'to_identity':annotations['identity'],'original_sources_unchanged':True,
                   'reset_to_draft':['v2-17'],'snapshot':str(snapshot.relative_to(ROOT)),
                   'guides':sum(f['source_kind']=='guide' if 'source_kind' in f else True for f in new['files']),
                   'api_source_files':3,'chunks':len(chunks),'windows':vectors['windows'],'api_calls':0}
        (ROOT/'runs/corpus_migration.json').write_text(json.dumps(migration,ensure_ascii=False,indent=2),encoding='utf-8')
        return migration
    except Exception:
        for relative in copied:
            shutil.copy2(snapshot/relative,ROOT/relative)
        raise
