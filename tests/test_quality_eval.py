import json
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import Mock, patch
from docpilot import quality_eval as q
from docpilot.review import write, digest


class QualityEvalTests(unittest.TestCase):
    def test_dry_run_has_zero_requests_and_does_not_construct_a_runner(self):
        with patch.object(q, 'Assistant') as assistant, patch.object(q, 'EvidenceAgent') as runner:
            p = q.run(['user-03'])
            self.assertEqual(p['api_calls'], 0); self.assertEqual(p['worst_case_calls'], 3)
            assistant.assert_not_called(); runner.assert_not_called()

    def test_budget_and_split_are_checked_before_any_model(self):
        with patch.object(q, 'Assistant') as assistant:
            for kwargs in ({'variants': ['fixed', 'native', 'evidence'], 'max_calls': 6},
                           {'case_ids': ['test-01']}, {'case_ids': ['user-03', 'user-03']}):
                with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                    q.run(**({'case_ids': ['user-03']} | kwargs))
            assistant.assert_not_called()
        self.assertEqual(q.run(['test-01'], split='prospective_test')['api_calls'], 0)

    def fixture(self, folder, stack):
        root = Path(folder); (root/'data').mkdir()
        (root/'data/index.json').write_text('[]')
        real_protocol, bank = q.suite()
        protocol = {**real_protocol, 'corpus_sha256': digest(root/'data/index.json')}
        proto = root/'protocol.json'; cases = root/'cases.jsonl'; reviews = root/'reviews.json'
        cases.write_bytes(q.CASE_FILE.read_bytes()); write(proto, protocol)
        write(reviews, {'protocol_sha256': digest(proto), 'reviews': []})
        for name, value in (('ROOT', root), ('PROTOCOL', proto), ('CASE_FILE', cases), ('REVIEWS', reviews)):
            stack.enter_context(patch.object(q, name, value))
        stack.enter_context(patch.object(q, 'suite', return_value=(protocol, bank)))
        stack.enter_context(patch.object(q, 'settings', return_value={
            'DOCPILOT_API_KEY': 'fake-secret', 'DOCPILOT_BASE_URL': 'https://example.org/v1', 'DOCPILOT_MODEL': protocol['model']}))
        stack.enter_context(patch.object(q, 'digest', side_effect=lambda path:
            'code-hash' if str(path).endswith('.py') else digest(path)))
        def saved(query, policy='evidence-ledger-v1', status='generated', calls=2):
            rid = ('a' if policy == 'evidence-ledger-v1' else 'b')*32
            result = {'run_id': rid, 'query': query, 'model': protocol['model'],
                      'corpus_sha256': protocol['corpus_sha256'], 'status': status,
                      'model_calls': calls, 'elapsed_seconds': 1, 'usage': {'total_tokens': 20},
                      'agent': {'policy': policy, 'events': [], 'counters': {'tool_rejections': 0}}}
            write(root/'runs'/(rid+'.json'), result)
            return result
        return root, saved

    def test_execution_binds_runs_and_does_not_score_pending_as_passed(self):
        with tempfile.TemporaryDirectory() as folder, ExitStack() as stack:
            root, saved = self.fixture(folder, stack)
            stack.enter_context(patch.object(q, 'Assistant'))
            runner = stack.enter_context(patch.object(q, 'EvidenceAgent'))
            runner.return_value.ask.side_effect = lambda query, **kw: saved(query)
            data = q.run(['user-03'], execute=True)
            self.assertEqual(data['api_calls'], 2); self.assertEqual(data['status'], 'completed')
            stack.enter_context(patch.object(q, 'load_run', side_effect=lambda rid:
                json.loads((root/'runs'/(rid+'.json')).read_text(encoding='utf8'))))
            score = q.score(data['batch_path'])['variants']['evidence']
            self.assertEqual(score['reviewed'], 0)
            self.assertEqual(score['pending_review'], ['a'*32])
            self.assertIsNone(score['required_point_coverage'])
            self.assertIsNone(score['retrieval_evidence_recall'])

    def test_failure_stops_remaining_variants_without_retry(self):
        with tempfile.TemporaryDirectory() as folder, ExitStack() as stack:
            _, saved = self.fixture(folder, stack)
            stack.enter_context(patch.object(q, 'Assistant'))
            first = stack.enter_context(patch.object(q, 'Agent'))
            second = stack.enter_context(patch.object(q, 'EvidenceAgent'))
            first.return_value.ask.side_effect = lambda query, **kw: saved(query, 'bounded-native-tools-v1', 'agent_failed', 1)
            data = q.run(['user-03'], ['native', 'evidence'], execute=True, max_calls=6)
            self.assertEqual(data['status'], 'stopped_after_failure'); self.assertEqual(data['api_calls'], 1)
            second.assert_not_called()

    def test_fixed_comparison_explicitly_uses_non_thinking_options(self):
        with tempfile.TemporaryDirectory() as folder, ExitStack() as stack:
            _, saved = self.fixture(folder, stack)
            assistant = stack.enter_context(patch.object(q, 'Assistant'))
            assistant.return_value.ask.side_effect = lambda query, **kw: saved(query, 'fixed', calls=1)
            q.run(['user-03'], ['fixed'], execute=True, max_calls=1)
            self.assertTrue(assistant.return_value.ask.call_args.kwargs['non_thinking'])

    def test_cannot_relabel_an_evidence_run_as_native(self):
        with tempfile.TemporaryDirectory() as folder, ExitStack() as stack:
            root, saved = self.fixture(folder, stack)
            stack.enter_context(patch.object(q, 'Assistant'))
            runner = stack.enter_context(patch.object(q, 'EvidenceAgent'))
            runner.return_value.ask.side_effect = lambda query, **kw: saved(query)
            data = q.run(['user-03'], execute=True)
            data['rows'][0]['variant'] = 'native'; write(root/data['batch_path'], data)
            stack.enter_context(patch.object(q, 'load_run', side_effect=lambda rid:
                json.loads((root/'runs'/(rid+'.json')).read_text(encoding='utf8'))))
            with self.assertRaises(ValueError): q.score(data['batch_path'])

    def test_frozen_case_file_detects_edits(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'cases.jsonl'; path.write_text('{}')
            with patch.object(q, 'CASE_FILE', path), self.assertRaises(ValueError): q.suite()

    def test_fixed_generation_failure_stops_before_agent_requests(self):
        with tempfile.TemporaryDirectory() as folder, ExitStack() as stack:
            _, saved = self.fixture(folder, stack)
            assistant=stack.enter_context(patch.object(q,'Assistant'))
            agent=stack.enter_context(patch.object(q,'EvidenceAgent'))
            assistant.return_value.ask.side_effect=lambda query,**kw:saved(query,'fixed','generation_failed',1)
            data=q.run(['user-03'],['fixed','evidence'],execute=True,max_calls=4)
            self.assertEqual(data['status'],'stopped_after_failure')
            self.assertEqual(data['api_calls'],1);agent.assert_not_called()

    def prepare_report_batch(self,folder,stack):
        root,saved=self.fixture(folder,stack)
        stack.enter_context(patch.object(q,'Assistant'))
        runner=stack.enter_context(patch.object(q,'EvidenceAgent'))
        runner.return_value.ask.side_effect=lambda query,**kw:saved(query)
        batch=q.run(['user-03'],execute=True)
        stack.enter_context(patch.object(q,'load_run',side_effect=lambda rid:
            json.loads((root/'runs'/(rid+'.json')).read_text(encoding='utf8'))))
        return root,batch

    def test_report_keeps_unreviewed_results_pending(self):
        with tempfile.TemporaryDirectory() as folder,ExitStack() as stack:
            _,batch=self.prepare_report_batch(folder,stack)
            rendered=q.report(batch['batch_path'])
            self.assertEqual(rendered['api_calls'],0)
            self.assertIn('待审核',rendered['markdown'])
            row=next(line for line in rendered['markdown'].splitlines() if line.startswith('| 证据清单Agent'))
            self.assertNotEqual(row.split('|')[4].strip(),'0/0')
            self.assertIn('20',rendered['markdown'])

    def test_report_rejects_changed_runs_before_writing(self):
        with tempfile.TemporaryDirectory() as folder,ExitStack() as stack:
            root,batch=self.prepare_report_batch(folder,stack)
            (root/'runs'/('a'*32+'.json')).write_text('{}')
            with self.assertRaises(ValueError):q.report(batch['batch_path'],'docs/report.md')
            self.assertFalse((root/'docs/report.md').exists())

    def test_report_writes_only_an_explicit_document_destination(self):
        with tempfile.TemporaryDirectory() as folder,ExitStack() as stack:
            root,batch=self.prepare_report_batch(folder,stack)
            with self.assertRaises(ValueError):q.report(batch['batch_path'],'.env')
            self.assertFalse((root/'.env').exists())
            rendered=q.report(batch['batch_path'],'docs/comparison.md')
            self.assertEqual((root/'docs/comparison.md').read_text(encoding='utf8'),rendered['markdown'])
