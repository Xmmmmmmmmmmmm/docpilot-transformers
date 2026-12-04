import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from docpilot.answering import validate_answer
from docpilot.history import load_run
from docpilot.acceptance import run


class AnswerTests(unittest.TestCase):
    def test_model_fields_cannot_overwrite_run_metadata_or_add_uncited_summary(self):
        payload = {'claims': [{'text': '有依据的结论', 'citations': ['real']}], 'limitations': [],
                   'insufficient_evidence': False, 'answer': '未引用的总结', 'model_calls': 0, 'run_id': 'fake'}
        result = validate_answer(payload, {'real'}, require_claims=True)
        self.assertNotIn('model_calls', result)
        self.assertNotIn('run_id', result)
        self.assertNotIn('未引用的总结', result['answer'])
        self.assertEqual(result['citations'], ['real'])

    def test_each_claim_needs_its_own_known_citation(self):
        for citations in ([], ['invented']):
            with self.subTest(citations=citations), self.assertRaises(ValueError):
                validate_answer({'claims': [{'text': 'a', 'citations': citations}], 'limitations': [],
                                 'insufficient_evidence': False}, {'real'}, require_claims=True)

    def test_refusal_requires_gap_and_does_not_invent_a_citation(self):
        result = validate_answer({'claims': [], 'limitations': ['资料不含密码'],
                                  'insufficient_evidence': True}, {'irrelevant'}, require_claims=True)
        self.assertEqual(result['citations'], [])
        for invalid in ({'claims': [], 'limitations': [], 'insufficient_evidence': True},
                        {'claims': [], 'limitations': ['缺口'], 'insufficient_evidence': False}):
            with self.assertRaises(ValueError):
                validate_answer(invalid, {'real'}, require_claims=True)

    def test_new_generation_rejects_legacy_schema(self):
        legacy = {'answer': 'a', 'citations': ['real'], 'insufficient_evidence': False}
        self.assertEqual(validate_answer(legacy, {'real'})['answer'], 'a')
        with self.assertRaises(ValueError):
            validate_answer(legacy, {'real'}, require_claims=True)

    def test_run_history_never_resolves_arbitrary_path_or_calls_model(self):
        with tempfile.TemporaryDirectory() as folder, patch('docpilot.history.ROOT', Path(folder)), patch('docpilot.llm.urlopen') as api:
            (Path(folder)/'runs').mkdir()
            rid = 'a'*32
            (Path(folder)/'runs'/(rid+'.json')).write_text(json.dumps({'run_id': rid, 'answer': 'old'}))
            self.assertEqual(load_run(rid)['answer'], 'old')
            for path in ('../.env', rid+'/../secret', 'ranking_comparison', 'A'*32):
                with self.assertRaises(ValueError):
                    load_run(path)
            api.assert_not_called()

    def test_acceptance_defaults_offline_and_rejects_excess_budget(self):
        with patch('docpilot.acceptance.Assistant') as assistant:
            result = run(['padding', 'user-03'])
            self.assertEqual(result['model_calls'], 0)
            self.assertEqual(len(result['plan']), 2)
            assistant.assert_not_called()
            for ids, budget in ((['padding']*2, 3), (['padding','user-03'], 1), (['padding'], 4)):
                with self.assertRaises(ValueError):
                    run(ids, generate=True, max_calls=budget)
            assistant.assert_not_called()
