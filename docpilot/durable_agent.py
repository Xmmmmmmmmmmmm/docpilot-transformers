"""Optional LangGraph/SQLite native Agent, with a request journal before side effects."""
import hashlib
import json
import uuid
from importlib.metadata import version as package_version
try:
    from typing_extensions import TypedDict
except ImportError:
    from typing import TypedDict  # Base profile can import plan/status helpers without optional dependencies.
from .agent import AGENT_SYSTEM
from .agent_tools import Toolbox, ToolRejected, TOOLS, evidence
from .answering import validate_answer
from .corpus import ROOT, VERSION
from .durable_store import Journal, DurableError, checked_id, run_lock
from .llm import chat, parse_json, ModelError, native_options
from .review import digest, write
from .service import Assistant, settings

POLICY = 'durable-native-v1'
PROMPT_VERSION = 'grounded-agent-v1'


class RunState(TypedDict, total=False):
    run_id: str
    query: str
    backend: str
    identity: dict
    max_model_calls: int
    model_calls: int
    searches: int
    reads: int
    chars: int
    sources: dict
    exclusions: list
    messages: list
    usages: list
    seen: list
    events: list
    status: str
    phase: str
    reason: str
    answer: dict
    response: dict
    response_error: dict
    pending_call: dict
    tool_choice: str
    stop_tools: bool
    tool_rejections: int


def available():
    try:
        from langgraph.graph import StateGraph  # noqa: F401
        from langgraph.checkpoint.sqlite import SqliteSaver  # noqa: F401
        return True
    except ImportError:
        return False


def _event(state, event, **details):
    return state.get('events', []) + [{'step': len(state.get('events', []))+1, 'event': event, **details}]


class DurableAgent:
    def __init__(self, assistant=None, completion=None, config=None, database=None, after_response=None):
        if not available():
            raise DurableError('请先安装可选依赖：python -m pip install -r requirements-agent.txt')
        self.assistant = assistant
        self.completion = completion or chat
        self.config = dict(config if config is not None else settings())
        self.mode = 'injected_fixture' if completion is not None else 'live'
        self.database = (database or ROOT/'data/checkpoints/docpilot.sqlite3')
        self.journal = Journal(self.database)
        self.after_response = after_response

    def _identity(self):
        return {'workflow': POLICY, 'mode': self.mode, 'version': VERSION,
                'corpus_sha256': digest(ROOT/'data/index.json'),
                'manifest_sha256': digest(ROOT/'data/manifest.json'),
                'model': self.config.get('DOCPILOT_MODEL', ''),
                'endpoint_sha256': hashlib.sha256(self.config.get('DOCPILOT_BASE_URL', '').rstrip('/').encode()).hexdigest(),
                'request_options': native_options(self.config),
                'code_sha256': {name: digest(ROOT/name) for name in (
                    'docpilot/durable_agent.py', 'docpilot/durable_store.py', 'docpilot/agent.py',
                    'docpilot/agent_tools.py', 'docpilot/answering.py', 'docpilot/llm.py')},
                'packages': {name: package_version(name) for name in (
                    'langgraph', 'langgraph-checkpoint', 'langgraph-checkpoint-sqlite')}}

    def _box(self, state):
        def retrieve(q, backend):
            if self.assistant is None:
                self.assistant = Assistant()
            return self.assistant.retrieve_evidence(q, backend)
        box = Toolbox(retrieve, state['backend'])
        box.sources = dict(state['sources']); box.chars = state['chars']
        box.searches = state['searches']; box.reads = state['reads']
        box.exclusions = list(state['exclusions'])
        return box

    @staticmethod
    def _box_state(box):
        return {'sources': box.sources, 'chars': box.chars, 'searches': box.searches,
                'reads': box.reads, 'exclusions': box.exclusions}

    def _retrieve(self, state):
        box = self._box(state)
        try:
            _, items = box.search(state['query'])
            messages = [{'role': 'system', 'content': AGENT_SYSTEM}, {'role': 'user', 'content': json.dumps(
                {'question': state['query'], 'version': VERSION, 'evidence': evidence(items)}, ensure_ascii=False)}]
            key = json.dumps(['search_docs', {'query': state['query']}], sort_keys=True, ensure_ascii=False)
            return {**self._box_state(box), 'messages': messages, 'seen': [key], 'phase': 'retrieved',
                    'events': _event(state, 'initial_retrieval', source_ids=[s['id'] for s in items])}
        except (ValueError, KeyError, TypeError, OSError):
            return {**self._box_state(box), 'status': 'agent_failed', 'phase': 'finished',
                    'reason': 'retrieval_failed', 'events': _event(state, 'retrieval_failed')}

    def _prepare(self, state):
        if state['model_calls'] >= state['max_model_calls']:
            return {'status': 'agent_stopped', 'reason': 'model_budget_exhausted', 'phase': 'finished'}
        sequence = state['model_calls']+1
        choice = 'none' if (sequence == state['max_model_calls'] or state['stop_tools'] or
                            state['searches'] >= 2 and state['reads'] >= 1) else 'auto'
        messages = list(state['messages'])
        if choice == 'none':
            messages.append({'role': 'user', 'content': '工具预算或轮数已到边界。现在仅依据已获取证据返回最终JSON；关键证据不足时明确标记。'})
        return {'model_calls': sequence, 'tool_choice': choice, 'messages': messages, 'phase': 'model_prepared',
                'events': _event(state, 'request_prepared', sequence=sequence, tool_choice=choice)}

    @staticmethod
    def _safe_response(response):
        """Normalize the visible protocol only; never checkpoint provider reasoning."""
        if not isinstance(response, dict) or not isinstance(response.get('content'), str):
            raise ValueError('Invalid response')
        calls = response.get('tool_calls', [])
        if not isinstance(calls, list) or len(calls) > 4 or len(response['content']) > 64000:
            raise ValueError('Invalid response bounds')
        normalized = []
        for call in calls:
            fn = call.get('function') if isinstance(call, dict) else None
            if not isinstance(fn, dict) or call.get('type') != 'function' or not isinstance(call.get('id'), str) or not 0 < len(call['id']) <= 200:
                raise ValueError('Invalid tool call')
            if not isinstance(fn.get('name'), str) or not isinstance(fn.get('arguments'), str) or len(fn['arguments']) > 16000:
                raise ValueError('Invalid tool function')
            normalized.append({'id': call['id'], 'type': 'function', 'function': {
                'name': fn['name'], 'arguments': fn['arguments']}})
        message = {'role': 'assistant', 'content': response['content'] or None}
        if normalized:
            message['tool_calls'] = normalized
        usage = response.get('usage')
        return {'content': response['content'], 'tool_calls': normalized, 'message': message,
                'finish_reason': response.get('finish_reason') if isinstance(response.get('finish_reason'), str) else None,
                'usage': {k: v for k, v in (usage or {}).items() if k in ('prompt_tokens', 'completion_tokens', 'total_tokens') and type(v) is int and v >= 0} if isinstance(usage, dict) else None}

    def _invoke(self, state):
        sequence = state['model_calls']
        fresh, status, cached = self.journal.reserve(state['run_id'], sequence)
        if not fresh:
            if status == 'in_flight':
                return {'status': 'blocked_uncertain_request', 'reason': 'request_delivery_uncertain', 'phase': 'finished'}
            return {'response': cached if status == 'complete' else {},
                    'response_error': cached if status == 'failed' else {}, 'phase': 'model_returned',
                    'events': _event(state, 'cached_response_reused', sequence=sequence)}
        try:
            response = self._safe_response(self.completion(self.config, state['messages'], max_tokens=1800,
                tools=TOOLS, tool_choice=state['tool_choice'], timeout=60, **native_options(self.config)))
            secret=self.config.get('DOCPILOT_API_KEY','')
            if len(secret)>=8 and secret in json.dumps(response,ensure_ascii=False):
                raise ValueError('Configured credential present in response')
        except Exception as exc:
            # No raw exception text or locals, including unexpected transport errors.
            allowed={'model_error','http_error','invalid_proxy_mode','invalid_timeout','invalid_thinking_mode',
                     'timeout','tls_error','connection_error','invalid_response'}
            error = {'code': exc.code if isinstance(exc, ModelError) and isinstance(exc.code,str) and exc.code in allowed else 'transport_or_protocol_error'}
            self.journal.finish(state['run_id'], sequence, 'failed', error)
            return {'response': {}, 'response_error': error, 'phase': 'model_returned',
                    'events': _event(state, 'model_request_failed', sequence=sequence, code=error['code'])}
        self.journal.finish(state['run_id'], sequence, 'complete', response)
        if self.after_response:
            self.after_response(sequence)
        return {'response': response, 'response_error': {}, 'phase': 'model_returned',
                'events': _event(state, 'model_response_saved', sequence=sequence)}

    def _consume(self, state):
        if state.get('response_error'):
            return {'status': 'agent_failed', 'reason': 'model_error', 'phase': 'finished'}
        response = state['response']; usages = state['usages'][:]
        if isinstance(response.get('usage'), dict):
            usages.append(response['usage'])
        calls = response.get('tool_calls', [])
        if not calls:
            try:
                answer = validate_answer(parse_json(response['content']), set(state['sources']), require_claims=True)
            except (ValueError, KeyError, TypeError):
                return {'usages': usages, 'status': 'agent_failed', 'reason': 'invalid_answer', 'phase': 'finished'}
            gap = answer['insufficient_evidence']
            return {'usages': usages, 'answer': answer, 'status': 'insufficient_evidence' if gap else 'generated',
                    'reason': 'answered_with_gap' if gap else 'answered', 'phase': 'finished',
                    'events': _event(state, 'final_answer', citation_ids=answer['citations'])}
        if state['tool_choice'] == 'none' or len(calls) != 1:
            return {'usages': usages, 'status': 'agent_stopped', 'reason': 'invalid_tool_batch', 'phase': 'finished'}
        return {'usages': usages, 'pending_call': calls[0], 'messages': state['messages']+[response['message']], 'phase': 'tool_pending'}

    def _tool(self, state):
        box = self._box(state); call = state['pending_call']; name = call['function']['name']
        seen = state['seen'][:]; rejected = state['tool_rejections']; stop = False
        try:
            args = json.loads(call['function']['arguments'])
            if name == 'search_docs' and isinstance(args, dict) and isinstance(args.get('query'), str):
                args = {**args, 'query': args['query'].strip()}
            key = json.dumps([name, args], sort_keys=True, ensure_ascii=False)
            if key in seen:
                raise ToolRejected('duplicate_action')
            seen.append(key); items = box.execute(name, args)
            observation = {'ok': True, 'evidence': evidence(items), 'remaining_searches': 2-box.searches,
                           'remaining_reads': 1-box.reads, 'source_exclusions': box.exclusions}
            events = _event(state, 'tool_result', name=name, arguments=args, source_ids=[s['id'] for s in items])
        except (ValueError, KeyError, TypeError, OSError) as exc:
            rejected += 1; stop = True
            code = str(exc) if isinstance(exc, ToolRejected) else 'invalid_arguments_or_source'
            observation = {'ok': False, 'error': code}; events = _event(state, 'tool_rejected', name=name, error=code)
        messages = state['messages']+[{'role': 'tool', 'tool_call_id': call['id'],
                                      'content': json.dumps(observation, ensure_ascii=False)}]
        return {**self._box_state(box), 'seen': seen, 'tool_rejections': rejected,
                'stop_tools': stop, 'messages': messages, 'phase': 'tool_complete', 'events': events}

    def _graph(self, saver, pause):
        from langgraph.graph import StateGraph, START, END
        builder = StateGraph(RunState)
        for name, fn in (('retrieve', self._retrieve), ('prepare_model', self._prepare),
                         ('invoke_model', self._invoke), ('consume_response', self._consume), ('execute_tool', self._tool)):
            builder.add_node(name, fn)
        def next_unless_stopped(next_node):
            return lambda state: next_node if state['status'] == 'agent_running' else END
        builder.add_edge(START, 'retrieve')
        builder.add_conditional_edges('retrieve', next_unless_stopped('prepare_model'))
        builder.add_conditional_edges('prepare_model', next_unless_stopped('invoke_model'))
        builder.add_conditional_edges('invoke_model', next_unless_stopped('consume_response'))
        builder.add_conditional_edges('consume_response', next_unless_stopped('execute_tool'))
        builder.add_edge('execute_tool', 'prepare_model')
        return builder.compile(checkpointer=saver, interrupt_after=['execute_tool'] if pause else [])

    def _public(self, state, pending, uncertain=None):
        uncertain = uncertain or []
        status = state['status']
        if uncertain:
            status = 'blocked_uncertain_request'
        elif pending and status == 'agent_running':
            status = 'agent_paused'
        result = {'run_id': state['run_id'], 'query': state['query'], 'retrieval_query': state['query'],
                  'version': VERSION, 'mode': 'durable_agent', 'requested_backend': state['backend'],
                  'model': state['identity']['model'], 'execution_mode': state['identity']['mode'],
                  'model_calls': state['model_calls'], 'actual_model_api_calls': None if state['identity']['mode'] == 'live' else 0,
                  'status': status, 'corpus_sha256': state['identity']['corpus_sha256'], 'elapsed_seconds': None,
                  'generation_prompt_version': PROMPT_VERSION, 'answer': None, 'claims': [], 'limitations': [], 'citations': [],
                  'results': list(state['sources'].values()), 'warning': None,
                  'rewrite': {'status': 'disabled', 'model_calls': 0, 'usage': None},
                  'usage': {k: sum(u.get(k, 0) for u in state['usages']) for k in ('prompt_tokens', 'completion_tokens', 'total_tokens')} if state['usages'] else None,
                  'durable': {'policy': POLICY, 'next_nodes': list(pending), 'uncertain_requests': uncertain,
                              'resumable': bool(pending and not uncertain and state['status'] == 'agent_running'),
                              'phase': state['phase']},
                  'agent': {'policy': POLICY, 'limits': {'model_calls': state['max_model_calls']},
                            'counters': {'model_calls': state['model_calls'], 'searches': state['searches'],
                                         'reads': state['reads'], 'tool_rejections': state['tool_rejections']},
                            'termination_reason': 'request_delivery_uncertain' if uncertain else state.get('reason', ''),
                            'events': state['events']}}
        result.update(state.get('answer', {}))
        if uncertain:
            result['warning'] = '上次请求可能已发出但响应未保存，已停止恢复，未重试模型。'
        if state.get('response_error'):
            result['model_error'] = state['response_error']
        return result

    def _operate(self, run_id, execute=False, initial=None):
        from langgraph.checkpoint.sqlite import SqliteSaver
        from langsmith import tracing_context
        saved, pause = self.journal.thread(run_id)
        # Status inspection is local/read-only; actual continuation is identity-bound.
        if execute and saved['identity'] != self._identity():
            raise DurableError('语料、模型、端点、代码或依赖身份已变化，拒绝恢复旧运行')
        with SqliteSaver.from_conn_string(str(self.journal.database)) as saver, tracing_context(enabled=False):
            graph = self._graph(saver, pause)
            cfg = {'configurable': {'thread_id': run_id}, 'recursion_limit': 30}
            snapshot = graph.get_state(cfg)
            uncertain = self.journal.uncertain(run_id)
            if execute and not uncertain:
                if initial is not None:
                    graph.invoke(initial, cfg, durability='sync')
                elif snapshot.next:
                    graph.invoke(None, cfg, durability='sync')
                elif not snapshot.values:
                    graph.invoke(saved, cfg, durability='sync')
                snapshot = graph.get_state(cfg)
                uncertain = self.journal.uncertain(run_id)
            state = snapshot.values or saved
            result = self._public(state, snapshot.next, uncertain)
            if execute:
                directory=ROOT/'runs' if self.mode=='live' else self.journal.database.parent/'fixture_records'
                write(directory/(run_id+'.json'), result)
            return result

    def start(self, query, backend='bm25', max_model_calls=3, pause_after_tool=False, run_id=None):
        if not isinstance(query, str) or not 0 < len(query.strip()) <= 800 or backend not in ('bm25', 'vector', 'hybrid', 'hybrid_terms', 'hybrid_bilingual'):
            raise DurableError('问题或检索后端不合法')
        if type(max_model_calls) is not int or not 1 <= max_model_calls <= 3 or type(pause_after_tool) is not bool:
            raise DurableError('预算需为1–3次，暂停选项需为布尔值')
        if self.mode == 'live' and not all(self.config.get(k) for k in ('DOCPILOT_API_KEY', 'DOCPILOT_BASE_URL', 'DOCPILOT_MODEL')):
            raise DurableError('模型配置不完整，请先运行doctor')
        secret=self.config.get('DOCPILOT_API_KEY','')
        if len(secret)>=8 and secret in query:
            raise DurableError('问题包含已配置凭据，未写入检查点')
        rid = checked_id(run_id or uuid.uuid4().hex)
        state = {'run_id': rid, 'query': query.strip(), 'backend': backend, 'identity': self._identity(),
                 'max_model_calls': max_model_calls, 'model_calls': 0, 'searches': 0, 'reads': 0, 'chars': 0,
                 'sources': {}, 'exclusions': [], 'messages': [], 'usages': [], 'seen': [], 'events': [],
                 'status': 'agent_running', 'phase': 'new', 'reason': '', 'answer': {}, 'stop_tools': False, 'tool_rejections': 0}
        with run_lock(self.database, rid):
            self.journal.create(rid, state, pause_after_tool)
            return self._operate(rid, True, state)

    def resume(self, run_id):
        checked_id(run_id)
        if self.mode == 'live' and not all(self.config.get(k) for k in ('DOCPILOT_API_KEY', 'DOCPILOT_BASE_URL', 'DOCPILOT_MODEL')):
            raise DurableError('模型配置不完整，请先运行doctor')
        with run_lock(self.database, run_id):
            return self._operate(run_id, True)

    def inspect(self, run_id):
        return self._operate(checked_id(run_id), False)
