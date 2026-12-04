import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from docpilot.rewrite import Rewriter, retrieve
from docpilot.retrieval import Searcher
from docpilot.llm import ModelError
from docpilot.service import Assistant

CONFIG = {'DOCPILOT_API_KEY': 'test-secret', 'DOCPILOT_BASE_URL': 'https://example.org/v1', 'DOCPILOT_MODEL': 'test-model'}
RESPONSE = {'content': '{"search_query":"padding variable length sentences batch"}',
            'usage': {'prompt_tokens': 100, 'completion_tokens': 10, 'total_tokens': 110}}


class RewriteTests(unittest.TestCase):
    def test_cache_avoids_second_model_request(self):
        with tempfile.TemporaryDirectory() as folder, patch('docpilot.rewrite.chat', return_value=RESPONSE) as model:
            rewriter = Rewriter(CONFIG, folder)
            first = rewriter.rewrite('句子有长有短怎么办？', 'v1')
            second = rewriter.rewrite('句子有长有短怎么办？', 'v1')
            self.assertEqual(first['status'], 'rewritten')
            self.assertTrue(second['cache_hit'])
            self.assertEqual(second['model_calls'], 0)
            self.assertIsNone(second['usage'])
            self.assertEqual(model.call_count, 1)
            self.assertNotIn('test-secret', next(Path(folder).glob('*.json')).read_text())

    def test_cache_separates_model_version_prompt_and_endpoint(self):
        rewriter = Rewriter(CONFIG)
        self.assertNotEqual(rewriter.key('中文', 'v1'), rewriter.key('中文', 'v2'))
        for field in ('DOCPILOT_MODEL', 'DOCPILOT_BASE_URL'):
            self.assertNotEqual(rewriter.key('中文', 'v1'), Rewriter({**CONFIG, field: 'other'}).key('中文', 'v1'))
        with patch('docpilot.rewrite.PROMPT_VERSION', 'new'):
            newer = rewriter.key('中文', 'v1')
        self.assertNotEqual(newer, rewriter.key('中文', 'v1'))

    def test_cache_only_never_calls_api(self):
        with tempfile.TemporaryDirectory() as folder, patch('docpilot.rewrite.chat') as model:
            r = Rewriter(CONFIG, folder).rewrite('中文问题', 'v1', allow_network=False)
            self.assertEqual(r['status'], 'cache_miss')
            model.assert_not_called()

    def test_corrupt_and_expired_cache_are_ignored_without_network(self):
        with tempfile.TemporaryDirectory() as folder, patch('docpilot.rewrite.chat') as model:
            rw = Rewriter(CONFIG, folder)
            path = Path(folder) / (rw.key('中文问题', 'v1') + '.json')
            for text in ('{broken', json.dumps({'created_at': 0, 'search_query': 'padding'})):
                path.write_text(text)
                self.assertEqual(rw.rewrite('中文问题', 'v1', False)['status'], 'cache_miss')
            model.assert_not_called()

    def test_english_query_skips_model(self):
        with patch('docpilot.rewrite.chat') as model:
            self.assertEqual(Rewriter(CONFIG).rewrite('padding max_length', 'v1')['status'], 'skipped')
            model.assert_not_called()

    def test_invalid_output_not_cached_but_usage_retained(self):
        with tempfile.TemporaryDirectory() as folder, patch('docpilot.rewrite.chat', return_value={**RESPONSE, 'content': 'not-json'}):
            r = Rewriter(CONFIG, folder).rewrite('中文问题', 'v1')
            self.assertEqual(r['status'], 'failed')
            self.assertEqual(r['usage']['total_tokens'], 110)
            self.assertEqual(list(Path(folder).glob('*.json')), [])

    def test_model_failure_falls_back_to_original_search(self):
        chunks = [{'id': '1', 'title': 'padding', 'heading': '', 'text': 'padding', 'version': 'v1'}]
        with tempfile.TemporaryDirectory() as folder, patch('docpilot.rewrite.chat', side_effect=ModelError('HTTP 403')):
            r = retrieve(Searcher(chunks), '如何填充？', 'v1', CONFIG, rewrite=True, cache_dir=folder)
            self.assertEqual(r['rewrite']['status'], 'failed')
            self.assertEqual(r['results'][0]['id'], '1')

    def test_original_api_identifiers_are_retained(self):
        with tempfile.TemporaryDirectory() as folder, patch('docpilot.rewrite.chat', return_value=RESPONSE):
            r = retrieve(Searcher([]), '解释 add_generation_prompt=False', 'v1', CONFIG, rewrite=True, cache_dir=folder)
            self.assertIn('add_generation_prompt=False', r['retrieval_query'])

    def test_combined_usage_counts_rewrite_and_generation(self):
        chunk = {'id': 'source', 'title': 'padding', 'heading': '', 'text': 'padding', 'version': 'v4.57.1'}
        generated = {'content': '{"claims":[{"text":"依据文档回答","citations":["source"]}],"limitations":[],"insufficient_evidence":false}',
                     'usage': {'prompt_tokens': 20, 'completion_tokens': 5, 'total_tokens': 25}}
        with tempfile.TemporaryDirectory() as folder, patch('docpilot.service.ROOT', Path(folder)), \
             patch('docpilot.rewrite.ROOT', Path(folder)), patch('docpilot.service.settings', return_value=CONFIG), \
             patch('docpilot.service.Searcher', return_value=Searcher([chunk])), \
             patch('docpilot.rewrite.chat', return_value=RESPONSE), patch('docpilot.service.chat', return_value=generated):
            r = Assistant().ask('如何填充？', rewrite=True, generate=True)
            self.assertEqual(r['model_calls'], 2)
            self.assertEqual(r['usage']['total_tokens'], 135)
            self.assertEqual(r['status'], 'generated')

    def test_default_request_is_offline(self):
        with patch('docpilot.service.chat') as generate, patch('docpilot.rewrite.chat') as rewrite:
            Assistant().ask('如何填充？')
            generate.assert_not_called()
            rewrite.assert_not_called()

    def test_evaluation_never_calls_model(self):
        from docpilot.evaluate import evaluate
        with patch('docpilot.llm.urlopen') as network:
            report = evaluate('evaluation/dev_v2.jsonl')
            self.assertEqual(report['model_calls'], 0)
            self.assertEqual(report['variants']['bm25']['scored_total'], 18)
            self.assertEqual(report['variants']['bm25']['manual_review_count'], 2)
            network.assert_not_called()

    def test_cache_only_cannot_generate(self):
        with patch('docpilot.service.chat') as model:
            with self.assertRaises(ValueError):
                Assistant().ask('如何填充？', cache_only=True, generate=True)
            model.assert_not_called()
