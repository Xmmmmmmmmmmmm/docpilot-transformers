"""Curated recorded examples and a source-only local release archive."""
import hashlib
import json
import os
import re
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from .corpus import ROOT
from .review import digest, write

NAMED_RECORDS = (
    'dev_v2_vector_comparison.json','context_plan.json','context_batch.json',
    'decode_validation_plan.json','decode_generation_20261201.json',
    'remaining_acceptance_batch1.json','remaining_acceptance_batch2.json',
    'remaining_acceptance_20261130.json',
    'tool_compatibility_20261201.json','agent_acceptance_20261201.json',
    'agent_retest_20261201.json',
    'quality_batch_5d0b46d250404f91b288eb563419d734.json',
    'quality_batch_038280f3d20d44ea94757e3f29ae7d5c.json',
    'quality_batch_3c332b91abb24e9d8684d224cf87eeda.json',
    'quality_batch_c844183754f649ff89d0848528c6c9d7.json',
    'quality_batch_9d98d24ade474234be35a2b5b06b3672.json',
    'quality_batch_final_prospective_20261201.json',
    'live_durable_acceptance_20261201.json','final_acceptance_20261201.json',
    '7c2d96864599412f9e9f1db1f30c5762.json',
)
SOURCE_FILES = ('.env.example','.gitignore','.gitattributes','LICENSE','THIRD_PARTY_NOTICES.md','README.md','CHANGELOG.md',
                'requirements-vector.txt','requirements-vector.lock.txt','requirements-agent.txt','requirements-agent.lock.txt',
                'web.html','web.js','review.html','review-parser.js')
SOURCE_DIRS = ('docpilot','docs','evaluation','examples','licenses','tests','scripts','.github')


def recorded_path(relative):
    parts=relative.split('/')
    if len(parts)!=2 or parts[0]!='runs' or not (re.fullmatch(r'[a-f0-9]{32}\.json',parts[1]) or parts[1] in NAMED_RECORDS):
        raise ValueError('Recorded artifact path is not allowlisted')
    return ROOT/relative


def reject_secrets(content):
    """Never print a credential or its prefix, including on rejection."""
    from .service import settings
    secret_values=[settings().get('DOCPILOT_API_KEY',''),os.environ.get('OPENAI_API_KEY','')]
    if any(len(value)>=8 and value.encode() in content for value in secret_values):
        raise ValueError('Sensitive credential found; archive/export aborted')


def export_demo():
    reviews=json.loads((ROOT/'evaluation/answer_reviews.json').read_text(encoding='utf-8'))
    approved=reviews['reviews'][:]
    quality_reviews=ROOT/'evaluation/quality_reviews_v1.json'
    if quality_reviews.exists():
        approved.extend(json.loads(quality_reviews.read_text(encoding='utf-8'))['reviews'])
    files={}
    for review in approved:
        if not review.get('approved'):
            continue
        path=recorded_path('runs/'+review['run_id']+'.json')
        if digest(path)!=review['run_sha256']:
            raise ValueError('Recorded answer differs from approved review')
        files['runs/'+path.name]=path.read_bytes()
    for name in NAMED_RECORDS:
        path=recorded_path('runs/'+name)
        files['runs/'+name]=path.read_bytes()
    # Validate the whole set before writing any exported file.
    for content in files.values():
        reject_secrets(content)
        json.loads(content)
    folder=ROOT/'examples/recorded'
    records=[]
    for relative,content in sorted(files.items()):
        target=folder/relative;target.parent.mkdir(parents=True,exist_ok=True)
        target.write_bytes(content)
        records.append({'path':relative,'sha256':hashlib.sha256(content).hexdigest(),'bytes':len(content)})
    manifest={'created_at':datetime.now(timezone.utc).isoformat(),'type':'curated_historical_development_examples',
              'not_live_generation':True,'not_heldout':True,'api_calls':0,
              'cases_sha256':digest(ROOT/'evaluation/answer_cases.jsonl'),
              'reviews_sha256':digest(ROOT/'evaluation/answer_reviews.json'),'files':records}
    if quality_reviews.exists():
        manifest['quality_reviews_sha256']=digest(quality_reviews)
        manifest['quality_protocol_sha256']=digest(ROOT/'evaluation/quality_protocol_v1.json')
    write(folder/'manifest.json',manifest)
    return {'files':len(records),'bytes':sum(r['bytes'] for r in records),'api_calls':0,'destination':'examples/recorded'}


def restore_demo():
    folder=ROOT/'examples/recorded'
    manifest=json.loads((folder/'manifest.json').read_text(encoding='utf-8'))
    if manifest['cases_sha256']!=digest(ROOT/'evaluation/answer_cases.jsonl') or manifest['reviews_sha256']!=digest(ROOT/'evaluation/answer_reviews.json'):
        raise ValueError('Recorded examples and evaluation labels differ')
    for key,filename in (('quality_reviews_sha256','quality_reviews_v1.json'),('quality_protocol_sha256','quality_protocol_v1.json')):
        if key in manifest and manifest[key]!=digest(ROOT/'evaluation'/filename):
            raise ValueError('Recorded quality examples and protocol/reviews differ')
    copies=[]
    for record in manifest['files']:
        destination=recorded_path(record['path'])
        content=(folder/record['path']).read_bytes()
        if hashlib.sha256(content).hexdigest()!=record['sha256']:
            raise ValueError('Recorded example checksum mismatch')
        if destination.exists() and digest(destination)!=record['sha256']:
            raise ValueError('Existing local artifact differs; restore in a clean project directory')
        copies.append((destination,content))
    for destination,content in copies:
        destination.parent.mkdir(parents=True,exist_ok=True)
        if not destination.exists():
            destination.write_bytes(content)
    return {'restored':len(copies),'api_calls':0,'generation':False,'historical_examples':True}


def package(output='build/docpilot-v0.1.0-candidate.zip',version='0.1.0'):
    if not re.fullmatch(r'\d+\.\d+\.\d+(?:-[A-Za-z0-9.-]+)?',version):raise ValueError('Invalid local version label')
    destination=Path(output)
    if not destination.is_absolute():destination=ROOT/destination
    if destination.suffix!='.zip':raise ValueError('Release output must be a .zip file')
    selected=[]
    for name in SOURCE_FILES:
        if (ROOT/name).is_file():selected.append(ROOT/name)
    for name in SOURCE_DIRS:
        folder=ROOT/name
        if folder.exists():
            selected.extend(p for p in folder.rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix not in ('.pyc','.pyo'))
    archive_files={}
    for path in sorted(set(selected)):
        if not path.resolve().is_relative_to(ROOT.resolve()):raise ValueError('Source link escapes project root')
        content=path.read_bytes();reject_secrets(content)
        archive_files[path.relative_to(ROOT).as_posix()]=content
    for required in ('README.md','LICENSE','.env.example','evaluation/corpus_recipe.json','examples/recorded/manifest.json'):
        if required not in archive_files:raise ValueError('Required release file missing: '+required)
    manifest={'type':'local_source_release_candidate','version':version,'created_at':datetime.now(timezone.utc).isoformat(),
              'contains_model_weights':False,'contains_live_keys':False,'api_calls':0,
              'files':[{'path':name,'sha256':hashlib.sha256(body).hexdigest(),'bytes':len(body)} for name,body in archive_files.items()]}
    destination.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(destination,'w',zipfile.ZIP_DEFLATED) as archive:
        for name,content in archive_files.items():archive.writestr(name,content)
        archive.writestr('RELEASE_MANIFEST.json',json.dumps(manifest,indent=2))
    return {'archive':str(destination.resolve()),'files':len(archive_files),'bytes':destination.stat().st_size,
            'sha256':digest(destination),'api_calls':0,'published':False}
