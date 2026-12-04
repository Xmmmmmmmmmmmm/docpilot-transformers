import tempfile
import unittest
from unittest.mock import patch
from docpilot.ranking import rerank
from docpilot.retrieval import Searcher
from docpilot.rewrite import retrieve


class RankingTests(unittest.TestCase):
    def test_body_whole_token_coverage_not_title_or_substring(self):
        items = [{'id': 'example', 'text': 'stop_probability', 'title': 'top_p', 'score': .9},
                 {'id': 'definition', 'text': 'top_p nucleus sampling', 'title': '', 'score': .1}]
        result = rerank({'results': items, 'mode': 'hybrid_rrf'}, 'top_p 是什么？')
        self.assertEqual(result['results'][0]['id'], 'definition')
        self.assertEqual(result['results'][0]['score'], .1)
        self.assertEqual(items[0]['id'], 'example')  # Preserve baseline for paired comparison.

    def test_no_terms_and_equal_coverage_preserve_fused_order(self):
        items = [{'id': str(i), 'text': 'padding', 'score': 1} for i in range(8)]
        for query in ('怎样处理不同长度的句子？', 'padding 如何设置？'):
            result = rerank({'results': items, 'mode': 'hybrid_rrf'}, query)
            self.assertEqual([c['id'] for c in result['results']], ['0', '1', '2', '3', '4'])
        self.assertEqual(rerank({'results': [], 'mode': 'hybrid_rrf'}, '中文')['ranking']['status'], 'skipped_no_terms')

    def test_rewrite_cannot_add_terms_to_ranking(self):
        chunks = [{'id': 'original', 'title': '', 'heading': '', 'text': 'return_tensors', 'version': 'v1'},
                  {'id': 'invented', 'title': 'temperature', 'heading': 'temperature', 'text': 'temperature', 'version': 'v1'}]
        response = {'content': '{"search_query":"temperature"}', 'usage': None}
        with tempfile.TemporaryDirectory() as folder, patch('docpilot.rewrite.chat', return_value=response):
            config = {'DOCPILOT_BASE_URL': 'https://example.org/v1', 'DOCPILOT_MODEL': 'test'}
            result = retrieve(Searcher(chunks), '解释 return_tensors', 'v1', config, rewrite=True,
                              cache_dir=folder, term_rerank=True)
        self.assertEqual(result['results'][0]['id'], 'original')
        self.assertEqual(result['ranking']['terms'], ['return_tensors'])

    def test_rerank_stays_offline_and_preserves_version_filter(self):
        chunks = [{'id': 'wrong', 'title': '', 'heading': '', 'text': 'top_p temperature', 'version': 'v2'},
                  {'id': 'right', 'title': '', 'heading': '', 'text': 'top_p', 'version': 'v1'}]
        with patch('docpilot.llm.urlopen') as network:
            result = retrieve(Searcher(chunks), 'top_p temperature', 'v1', {}, term_rerank=True)
            network.assert_not_called()
        self.assertEqual([c['id'] for c in result['results']], ['right'])
