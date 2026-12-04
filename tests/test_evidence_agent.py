import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from docpilot.evidence_agent import EvidenceAgent
from docpilot.corpus import VERSION
from docpilot.llm import ModelError
from test_evidence_ledger import point, final, TEXT

CONFIG = {'DOCPILOT_API_KEY': 'fake-secret', 'DOCPILOT_BASE_URL': 'https://example.org/v1', 'DOCPILOT_MODEL': 'test'}
SOURCE = {'id': 's', 'path': 'docs/a.md', 'start': 1, 'end': 3, 'title': 'A', 'heading': 'A',
          'text': TEXT, 'version': VERSION, 'revision': 'a'*40}


def plan(p, action=None):
    calls = [{'id': 'call1', 'type': 'function', 'function': {'name': 'submit_evidence_plan',
              'arguments': json.dumps({'items': [p], 'action': action or {'kind': 'answer'}})}}]
    return {'content': '', 'tool_calls': calls, 'message': {'role': 'assistant', 'content': None, 'tool_calls': calls},
            'usage': {'total_tokens': 10}}


def answer(p=None):
    return {'content': json.dumps(final(p)), 'tool_calls': [], 'usage': {'total_tokens': 20}}


class FakeAssistant:
    def retrieve_evidence(self, q, backend): return {'results': [SOURCE]}


class EvidenceAgentTests(unittest.TestCase):
    def run_agent(self, responses, **kwargs):
        with tempfile.TemporaryDirectory() as folder, patch('docpilot.evidence_agent.ROOT', Path(folder)), \
                patch('docpilot.evidence_agent.settings', return_value=CONFIG):
            (Path(folder)/'data').mkdir(); (Path(folder)/'data/index.json').write_text('[]')
            model = Mock(side_effect=responses)
            result = EvidenceAgent(FakeAssistant(), model).ask('question', **kwargs)
            saved = json.loads((Path(folder)/'runs'/(result['run_id']+'.json')).read_text(encoding='utf8'))
            self.assertEqual(saved['agent'], result['agent'])
            self.assertNotIn('fake-secret', json.dumps(saved))
            return result, model

    def test_early_answer_has_verified_plan_and_two_requests(self):
        r, model = self.run_agent([plan(point()), answer()])
        self.assertEqual(r['status'], 'generated'); self.assertEqual(r['model_calls'], 2)
        self.assertEqual(r['evidence_ledger']['validation'], 'source_quote_and_structure_only')
        self.assertNotIn('tools', model.call_args_list[-1].kwargs)

    def test_gap_search_reassessment_and_final_are_bounded(self):
        action = {'kind': 'search', 'point_id': 'p1', 'query': 'specific condition'}
        r, model = self.run_agent([plan(point('missing'), action), plan(point()), answer()])
        self.assertEqual(r['model_calls'], 3); self.assertEqual(r['agent']['counters']['searches'], 2)
        self.assertTrue(any(e['event'] == 'gap_route' and e['point_id'] == 'p1' for e in r['agent']['events']))
        self.assertEqual(r['usage']['total_tokens'], 40)

    def test_two_request_budget_reserves_final_answer_and_exposes_gap(self):
        action = {'kind': 'search', 'point_id': 'p1', 'query': 'specific condition'}
        r, model = self.run_agent([plan(point('missing'), action), answer(point('partial'))], max_model_calls=2)
        self.assertEqual(r['status'], 'insufficient_evidence'); self.assertTrue(r['coverage_guard_applied'])
        self.assertEqual(model.call_count, 2)

    def test_unknown_gap_and_duplicate_search_never_execute(self):
        for action in ({'kind': 'search', 'point_id': 'unknown', 'query': 'q'},
                       {'kind': 'search', 'point_id': 'p1', 'query': 'question'}):
            r, _ = self.run_agent([plan(point('missing'), action), answer(point('missing'))])
            self.assertEqual(r['agent']['counters']['searches'], 1)
            self.assertEqual(r['agent']['counters']['tool_rejections'], 1)

    def test_fabricated_quote_fails_without_retry(self):
        p = point(); p['evidence'][0]['quote'] = 'a fabricated source quotation'
        r, model = self.run_agent([plan(p)])
        self.assertEqual(r['agent']['termination_reason'], 'invalid_ledger_or_answer')
        self.assertEqual(model.call_count, 1)

    def test_changed_requirements_in_final_are_rejected(self):
        changed = point(); changed['requirement'] = 'A different question'
        r, _ = self.run_agent([plan(point()), answer(changed)])
        self.assertEqual(r['status'], 'agent_failed'); self.assertIsNone(r['answer'])
        self.assertEqual(r['validation_error']['code'],'ledger_validation')
        self.assertIn('Requirement changed',r['validation_error']['check'])
        self.assertIn('candidate_answer',r)

    def test_transport_failure_does_not_retry(self):
        r, model = self.run_agent([ModelError('controlled failure')])
        self.assertEqual(r['agent']['termination_reason'], 'model_error'); self.assertEqual(model.call_count, 1)

    def test_insufficient_request_budget_rejected_before_any_call(self):
        with self.assertRaises(ValueError): self.run_agent([], max_model_calls=1)
