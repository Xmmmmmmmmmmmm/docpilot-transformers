"""Hands-on budget exercise using the existing test fixtures; no model/network."""
import json
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from test_agent import AgentTests, answer, tool

# Change this to 1 or 3, then run the script again.
MODEL_LIMIT = 1


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    case = AgentTests('test_parallel_calls_and_calls_when_disabled_never_execute')
    responses = [tool('search_docs', {'query': 'specific term'})]
    if MODEL_LIMIT > 1:
        responses.append(answer())
    with patch('socket.socket', side_effect=AssertionError('Network prohibited in this exercise')):
        result, model = case.run_agent(responses, max_model_calls=MODEL_LIMIT)
    assert result['model_calls'] <= MODEL_LIMIT
    if MODEL_LIMIT == 1:
        assert result['agent']['counters']['searches'] == 1
        assert result['agent']['termination_reason'] == 'invalid_tool_batch'
        assert model.call_args.kwargs['tool_choice'] == 'none'
    else:
        assert result['agent']['counters']['searches'] == 2
        assert result['status'] == 'generated'
    output = {
        'fixture_only': True, 'actual_model_api_calls': 0,
        'configured_limit': MODEL_LIMIT, 'fixture_model_calls': model.call_count,
        'status': result['status'], 'counters': result['agent']['counters'],
        'termination_reason': result['agent']['termination_reason'],
        'explanation': '1轮时工具已禁用；假模型仍请求工具会被应用拒绝。3轮上限允许补检索后提前回答。'
    }
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return output


if __name__ == '__main__':
    main()
