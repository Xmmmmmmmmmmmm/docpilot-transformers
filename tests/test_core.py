import unittest
from unittest.mock import patch
from docpilot.corpus import split_markdown
from docpilot.retrieval import Searcher
from docpilot.service import Assistant, validate_answer


class CoreTests(unittest.TestCase):
    def test_code_fence_and_source_lines(self):
        raw = '# Title\n\n## Example\n\nBefore\n\n```python\nx = 1\n\n# not a heading\nprint(x)\n```\n\nAfter\n'
        _, chunks = split_markdown(raw, max_chars=20)
        code = [c for c in chunks if 'print(x)' in c[3]]
        self.assertEqual(len(code), 1)
        start, end, heading, text = code[0]
        self.assertEqual(heading, 'Example')
        self.assertIn('```python', text)
        self.assertEqual(text.count('```'), 2)
        original_span = '\n'.join(raw.splitlines()[start - 1:end])
        self.assertEqual(text, original_span)

    def test_version_never_leaks(self):
        chunks = [{'id': str(i), 'title': 'padding', 'heading': '', 'text': 'padding', 'version': v}
                  for i, v in enumerate(['v1', 'v2'])]
        found = Searcher(chunks).search('padding', 'v1')['results']
        self.assertEqual([c['version'] for c in found], ['v1'])
        self.assertEqual(Searcher(chunks).search('padding', 'missing')['results'], [])

    def test_unknown_citation_rejected(self):
        with self.assertRaises(ValueError):
            validate_answer({'answer': 'a', 'citations': ['fake'], 'insufficient_evidence': False}, {'real'})

    def test_uncited_answer_rejected(self):
        with self.assertRaises(ValueError):
            validate_answer({'answer': 'a', 'citations': [], 'insufficient_evidence': False}, {'real'})

    def test_no_match_does_not_make_a_model_call(self):
        with patch('docpilot.service.Searcher', return_value=Searcher([])), patch('docpilot.llm.urlopen') as api:
            result = Assistant().ask('不存在的主题', generate=True)
            self.assertEqual(result['status'], 'no_results')
            api.assert_not_called()

    def test_oversized_code_is_not_truncated(self):
        raw = '# Example\n\n```python\n' + ('x = 123\n' * 100) + '```\n'
        _, chunks = split_markdown(raw, max_chars=40)
        self.assertTrue(any(c[3].count('x = 123') == 100 for c in chunks))


if __name__ == '__main__':
    unittest.main()
