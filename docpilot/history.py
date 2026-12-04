"""Read one saved run by opaque ID; never resolve a user-supplied path."""
import json
import re
from .corpus import ROOT


def load_run(run_id):
    if not isinstance(run_id, str) or not re.fullmatch(r'[a-f0-9]{32}', run_id):
        raise ValueError('运行编号格式错误')
    path = ROOT/'runs'/(run_id+'.json')
    if not path.exists():
        raise FileNotFoundError('运行记录不存在')
    data = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(data, dict) or data.get('run_id') != run_id:
        raise ValueError('运行记录内容与编号不一致')
    return data
