"""Rebuild the full pinned corpus without historical runs, vectors or annotations."""
import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from . import corpus


def checked_path(base, relative):
    name = PurePosixPath(relative)
    if not relative or '\\' in relative or ':' in relative or name.is_absolute() or '..' in name.parts:
        raise ValueError('Recipe path must be a relative POSIX path')
    target = (base/relative).resolve()
    if not target.is_relative_to(base.resolve()):
        raise ValueError('Recipe path escapes its root')
    return target


def bootstrap(source_dir=None):
    root, data = corpus.ROOT.resolve(), corpus.DATA.resolve()
    recipe = json.loads((root/'evaluation/corpus_recipe.json').read_text(encoding='utf-8'))
    if not re.fullmatch(r'[0-9a-f]{40}',recipe['revision']):
        raise ValueError('Recipe revision must be a full commit')
    if source_dir is not None:
        source_dir=Path(source_dir).resolve()
    manifest_path, index_path = data/'manifest.json', data/'index.json'
    if manifest_path.exists():
        existing=json.loads(manifest_path.read_text(encoding='utf-8'))
        if existing.get('profile') != recipe['profile'] or existing.get('revision') != recipe['revision']:
            raise ValueError('Existing corpus differs; use a clean project directory or explicit migration')
        if [f['sha256'] for f in existing['files']] != [f['sha256'] for f in recipe['files']]:
            raise ValueError('Existing source identity differs; refusing to overwrite')
        for item in existing['files']:
            local=(root/item['local']).resolve()
            if not local.is_relative_to((data/'raw').resolve()) or hashlib.sha256(local.read_bytes()).hexdigest()!=item['sha256']:
                raise ValueError('Existing raw source failed verification')
        if index_path.exists() and hashlib.sha256(index_path.read_bytes()).hexdigest()==recipe['expected_index_sha256']:
            return {'status':'already_prepared','chunks':recipe['expected_chunks'],'api_calls':0,'network_downloads':0}
        if index_path.exists():
            raise ValueError('Existing index differs; refusing to overwrite')
        chunks=corpus.build()
        if hashlib.sha256(index_path.read_bytes()).hexdigest()!=recipe['expected_index_sha256']:
            raise ValueError('Index differs from recipe')
        return {'status':'index_rebuilt','chunks':len(chunks),'api_calls':0,'network_downloads':0}
    if index_path.exists():
        raise ValueError('Index exists without manifest; use a clean data directory')
    base = data/'raw'/recipe['revision']
    files, downloads = [], 0
    for item in recipe['files']:
        target=checked_path(base,item['cache_path'])
        if target.exists():
            content=target.read_bytes()
        elif source_dir is not None:
            content=checked_path(source_dir,item['cache_path']).read_bytes()
        else:
            checked_path(Path('logical'),item['path'])
            content=corpus.get(f"https://raw.githubusercontent.com/huggingface/transformers/{recipe['revision']}/{item['path']}")
            downloads+=1
        if hashlib.sha256(content).hexdigest()!=item['sha256']:
            raise ValueError('Source checksum mismatch: '+item['path'])
        target.parent.mkdir(parents=True,exist_ok=True)
        if not target.exists():
            target.write_bytes(content)
        entry={k:item[k] for k in ('path','sha256','source_kind','regions') if k in item}
        entry.update(local=str(target.relative_to(root)),download_url=f"https://raw.githubusercontent.com/huggingface/transformers/{recipe['revision']}/{item['path']}")
        files.append(entry)
    license_bytes=(root/'licenses/TRANSFORMERS-LICENSE').read_bytes()
    if hashlib.sha256(license_bytes).hexdigest()!=recipe['license_sha256']:
        raise ValueError('Bundled upstream license differs from pinned recipe')
    data.mkdir(parents=True,exist_ok=True)
    (data/'UPSTREAM_LICENSE').write_bytes(license_bytes)
    manifest={'version':recipe['version'],'revision':recipe['revision'],'profile':recipe['profile'],
              'fetched_at':datetime.now(timezone.utc).isoformat(),'files':files}
    temporary=data/'manifest.bootstrap.json'
    temporary.write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    os.replace(temporary,manifest_path)
    try:
        chunks=corpus.build()
        if len(chunks)!=recipe['expected_chunks'] or hashlib.sha256(index_path.read_bytes()).hexdigest()!=recipe['expected_index_sha256']:
            raise ValueError('Built corpus differs from the pinned recipe; do not use this index')
    except Exception:
        # Only newly created metadata, never an existing user's corpus.
        manifest_path.unlink(missing_ok=True)
        index_path.unlink(missing_ok=True)
        raise
    return {'status':'prepared','files':len(files),'chunks':len(chunks),'index_sha256':recipe['expected_index_sha256'],
            'api_calls':0,'network_downloads':downloads,'source':'local_verified_cache' if source_dir else 'pinned_upstream'}
