import json
import tempfile
import unittest
import importlib.util
from pathlib import Path
from unittest.mock import patch

try:
    import numpy as np
except ImportError:
    np = None

from docpilot.vector import exact_search, rrf, VectorError, VectorSearcher, MODEL_REVISION, PREPROCESSING, sha256, Encoder


@unittest.skipUnless(np is not None and all(importlib.util.find_spec(n) for n in ('onnxruntime', 'tokenizers')),
                     'Use the vector .venv or install requirements-vector.txt')
class VectorTests(unittest.TestCase):
    def setUp(self):
        self.chunks = [{'id': 'a', 'version': 'v1'}, {'id': 'b', 'version': 'v1'}, {'id': 'c', 'version': 'v2'}]

    def test_cosine_version_filter_and_parent_dedup(self):
        vectors = np.array([[1, 0], [.8, .6], [0, 1], [1, 0]], dtype=np.float32)
        found = exact_search(self.chunks, vectors, ['a', 'a', 'b', 'c'], [2, 0], 'v1', 5)
        self.assertEqual([r['id'] for r in found], ['a', 'b'])
        self.assertAlmostEqual(found[0]['score'], 1)

    def test_invalid_query_rejected(self):
        vectors = np.ones((1, 2), dtype=np.float32)
        for query in ([0, 0], [float('nan'), 1], [1, 2, 3]):
            with self.assertRaises(VectorError):
                exact_search(self.chunks, vectors, ['a'], query, 'v1', 5)

    def test_rrf_promotes_shared_results_without_mixing_raw_scores(self):
        result = rrf({'bm25': [{'id': 'a', 'score': 1000}, {'id': 'b', 'score': 1}],
                      'vector': [{'id': 'b', 'score': .9}, {'id': 'c', 'score': .8}]})
        self.assertEqual(result[0]['id'], 'b')
        self.assertEqual(result[0]['ranks'], {'bm25': 2, 'vector': 1})

    def test_rrf_duplicate_id_in_one_list_is_not_double_counted(self):
        result = rrf({'bm25': [{'id': 'a'}, {'id': 'a'}]})
        self.assertAlmostEqual(result[0]['score'], 1/61, places=7)

    def test_stale_corpus_is_rejected_before_model_load(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            (data / 'index.json').write_text('[]')
            vectors = data / 'vectors'
            vectors.mkdir()
            (vectors / 'manifest.json').write_text(json.dumps({'corpus_sha256': 'outdated'}))
            with patch('docpilot.vector.DATA', data), patch('docpilot.vector.VECTOR_DIR', vectors):
                with self.assertRaisesRegex(VectorError, '文档索引已变化'):
                    VectorSearcher([])

    def test_windows_all_retain_prefix_and_full_content(self):
        class FakeTokenizer:
            def encode(self, text, add_special_tokens=False):
                class Encoded:
                    ids = [7, 8] if text == 'passage: ' else list(range(2000))
                return Encoded()
        import threading
        obj = Encoder.__new__(Encoder)
        obj.lock, obj.tokenizer = threading.Lock(), FakeTokenizer()
        windows = obj.windows('passage: long content')
        self.assertGreater(len(windows), 1)
        covered = set()
        for window in windows:
            self.assertLessEqual(len(window.ids), 512)
            self.assertEqual(window.ids[:3], [0, 7, 8])
            covered.update(window.ids[3:-1])
        self.assertEqual(covered, set(range(2000)))
