"""Minimal unexpected-error records without exception text, locals or secrets."""
import json
import traceback
import uuid
from datetime import datetime, timezone
from pathlib import Path
from .corpus import ROOT


def record_error(exc):
    error_id = uuid.uuid4().hex
    record = {'error_id': error_id, 'created_at': datetime.now(timezone.utc).isoformat(),
              'exception_type': type(exc).__name__,
              'frames': [{'file': Path(f.filename).name, 'line': f.lineno, 'function': f.name}
                         for f in traceback.extract_tb(exc.__traceback__)]}
    try:
        folder = ROOT/'runs/errors'
        folder.mkdir(parents=True, exist_ok=True)
        (folder/(error_id+'.json')).write_text(json.dumps(record, indent=2), encoding='utf-8')
    except OSError:
        pass
    return error_id
