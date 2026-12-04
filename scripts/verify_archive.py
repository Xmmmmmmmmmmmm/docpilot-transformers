"""Verify a DocPilot candidate without extracting or running its contents."""
import argparse
import hashlib
import json
from pathlib import Path,PurePosixPath
import zipfile


def verify(path):
    with zipfile.ZipFile(path) as archive:
        names=archive.namelist()
        if len(names)!=len(set(names)):raise ValueError('Duplicate archive entry')
        manifest=json.loads(archive.read('RELEASE_MANIFEST.json'))
        records=manifest['files']
        expected=[r['path'] for r in records]
        if len(expected)!=len(set(expected)) or set(names)!=set(expected)|{'RELEASE_MANIFEST.json'}:
            raise ValueError('Manifest and archive file lists differ')
        for item in records:
            name=item['path'];parts=PurePosixPath(name)
            if parts.is_absolute() or '..' in parts.parts or ':' in name or '\\' in name or name=='.env' or name.startswith(('.venv/','data/','runs/','.git/')):
                raise ValueError('Unexpected release path')
            content=archive.read(name)
            if len(content)!=item['bytes'] or hashlib.sha256(content).hexdigest()!=item['sha256']:
                raise ValueError('Archive checksum mismatch')
    return {'status':'verified','files':len(records),'sha256':hashlib.sha256(Path(path).read_bytes()).hexdigest()}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('archive')
    print(json.dumps(verify(parser.parse_args().archive),indent=2))
