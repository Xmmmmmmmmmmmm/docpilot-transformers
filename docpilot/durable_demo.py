"""Cross-process recovery proof with injected responses and network prohibited."""
import json
import os
import subprocess
import sys
import uuid
from pathlib import Path
from unittest.mock import patch
from .corpus import ROOT
from .durable_agent import DurableAgent, available
from .durable_store import DurableError
from .review import write

DEMO_KEY = 'offline-demo-key-never-send-or-persist'
DEMO_CONFIG = {'DOCPILOT_API_KEY': DEMO_KEY, 'DOCPILOT_BASE_URL': 'https://offline.invalid/v1',
               'DOCPILOT_MODEL': 'offline-fixture'}


def worker(directory, action, run_id):
    directory = Path(directory)
    trace = directory/(run_id+'.calls.jsonl')
    def completion(config, messages, **kwargs):
        with trace.open('a', encoding='utf-8') as handle:
            handle.write(json.dumps({'pid': os.getpid(), 'action': action, 'kind': 'injected_fixture'})+'\n')
            handle.flush(); os.fsync(handle.fileno())
        if action == 'crash_in_flight':
            os._exit(91)
        observations = [m for m in messages if m['role'] == 'tool']
        if observations:
            evidence = json.loads(observations[-1]['content'])['evidence']
            return {'content': json.dumps({'claims': [{'text': '离线恢复演示：工具结果已接收。',
                    'citations': [evidence[0]['id']]}], 'limitations': [], 'insufficient_evidence': False}), 'tool_calls': []}
        return {'content': '', 'tool_calls': [{'id': 'offline_call', 'type': 'function', 'function': {
            'name': 'search_docs', 'arguments': json.dumps({'query': 'padding truncation'})}}]}
    def after_response(sequence):
        if action == 'crash_after_response' and sequence == 1:
            os._exit(92)
    with patch('socket.socket.connect', side_effect=AssertionError('Offline demo forbids network')) as network:
        agent = DurableAgent(completion=completion, config=DEMO_CONFIG,
                             database=directory/'sessions.sqlite3', after_response=after_response)
        result = agent.resume(run_id) if action == 'resume' else agent.start(
            'padding', pause_after_tool=action != 'control', run_id=run_id)
        if network.call_count:
            raise DurableError('离线演示出现意外网络请求')
    return {'pid': os.getpid(), 'actual_model_api_calls': 0, 'result': result}


def demo(directory=None):
    if not available():
        raise DurableError('请先安装requirements-agent.txt，再运行durable-demo')
    folder = Path(directory) if directory else ROOT/'build'/('durable-demo-'+uuid.uuid4().hex)
    folder = folder.resolve()
    if not folder.is_relative_to((ROOT/'build').resolve()):
        raise DurableError('离线演示目录必须位于本项目build内')
    folder.mkdir(parents=True, exist_ok=False)
    env = dict(os.environ)
    for key in list(env):
        if key.startswith(('DOCPILOT_', 'DASHSCOPE_', 'LANGSMITH_', 'LANGCHAIN_')) or key in (
                'OPENAI_API_KEY', 'HF_TOKEN', 'HUGGING_FACE_HUB_TOKEN', 'PYTHONPATH', 'PYTHONHOME'):
            env.pop(key, None)
    env['PYTHONIOENCODING'] = 'utf-8'
    # Deliberately enable ambient tracing; worker context must still prohibit it.
    env['LANGSMITH_TRACING'] = 'true'
    outputs = []
    def launch(action, rid, expected=0):
        completed = subprocess.run([sys.executable, '-m', 'docpilot.durable_demo', str(folder), action, rid],
                                   cwd=ROOT, env=env, capture_output=True, text=True, encoding='utf-8', timeout=40)
        if completed.returncode != expected:
            (folder/(action+'-failure.log')).write_text(completed.stderr, encoding='utf-8')
            raise DurableError('离线子进程验证失败：'+action)
        if expected:
            return None
        value = json.loads(completed.stdout); outputs.append(value)
        return value
    def count(rid):
        return len((folder/(rid+'.calls.jsonl')).read_text(encoding='utf-8').splitlines())
    rid = uuid.uuid4().hex
    paused = launch('start', rid)
    assert paused['result']['status'] == 'agent_paused' and count(rid) == 1
    finished = launch('resume', rid)
    assert finished['result']['status'] == 'generated' and count(rid) == 2
    assert paused['pid'] != finished['pid']
    repeated = launch('resume', rid)
    assert repeated['result']['status'] == 'generated' and count(rid) == 2
    control_id = uuid.uuid4().hex
    control = launch('control', control_id)
    for key in ('claims', 'citations', 'model_calls'):
        assert control['result'][key] == finished['result'][key]
    assert control['result']['agent']['counters'] == finished['result']['agent']['counters']
    uncertain_id = uuid.uuid4().hex
    launch('crash_in_flight', uncertain_id, 91)
    blocked = launch('resume', uncertain_id)
    assert blocked['result']['status'] == 'blocked_uncertain_request' and count(uncertain_id) == 1
    cached_id = uuid.uuid4().hex
    launch('crash_after_response', cached_id, 92)
    cached_pause = launch('resume', cached_id)
    assert cached_pause['result']['status'] == 'agent_paused' and count(cached_id) == 1
    cached_end = launch('resume', cached_id)
    assert cached_end['result']['status'] == 'generated' and count(cached_id) == 2
    assert any(e['event'] == 'cached_response_reused' for e in cached_end['result']['agent']['events'])
    for file in folder.glob('sessions.sqlite3*'):
        assert DEMO_KEY.encode() not in file.read_bytes()
    summary = {'type': 'cross_process_durable_offline_proof', 'actual_model_api_calls': 0,
               'injected_fixture': True, 'not_answer_quality_evaluation': True,
               'paused': paused['result']['agent']['counters'], 'resumed': finished['result']['agent']['counters'],
               'different_processes': True, 'repeated_resume_no_extra_call': True,
               'matches_uninterrupted_fixture': True, 'in_flight_request_not_retried': True,
               'saved_response_reused_after_crash': True, 'credential_not_in_database': True,
               'network_prohibited': True, 'source': 'actual_local_corpus_bm25',
               'proof_directory': str(folder), 'run_id': rid,
               'worker_pids': [o['pid'] for o in outputs]}
    write(folder/'summary.json', summary)
    return summary


if __name__ == '__main__':
    print(json.dumps(worker(*sys.argv[1:]), ensure_ascii=False))
