import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from docpilot import corpus
from docpilot.bootstrap import bootstrap,checked_path


class BootstrapTests(unittest.TestCase):
    def fixture(self,folder):
        root=Path(folder)/'project';cache=Path(folder)/'cache'
        (root/'evaluation').mkdir(parents=True);(root/'licenses').mkdir();cache.mkdir()
        content=b'# Guide\n\npadding and truncation\n';(cache/'guide.md').write_bytes(content)
        license_bytes=b'fixture license';(root/'licenses/TRANSFORMERS-LICENSE').write_bytes(license_bytes)
        revision='a'*40
        item={'path':'docs/source/en/guide.md','cache_path':'guide.md','sha256':hashlib.sha256(content).hexdigest()}
        reference=Path(folder)/'reference';data=reference/'data';raw=data/'raw'/revision;raw.mkdir(parents=True)
        (raw/'guide.md').write_bytes(content)
        (data/'manifest.json').write_text(json.dumps({'version':'v1','revision':revision,
            'files':[{'path':item['path'],'local':f'data/raw/{revision}/guide.md','sha256':item['sha256']}]}))
        with patch('docpilot.corpus.ROOT',reference),patch('docpilot.corpus.DATA',data):corpus.build()
        expected=hashlib.sha256((data/'index.json').read_bytes()).hexdigest()
        recipe={'version':'v1','revision':revision,'profile':'expanded-test','expected_chunks':1,
                'expected_index_sha256':expected,'license_sha256':hashlib.sha256(license_bytes).hexdigest(),'files':[item]}
        (root/'evaluation/corpus_recipe.json').write_text(json.dumps(recipe))
        return root,cache,recipe

    def test_clean_initialization_needs_no_prior_annotations_or_model(self):
        with tempfile.TemporaryDirectory() as folder:
            root,cache,recipe=self.fixture(folder)
            # Exercise an alias for the same directory, as on Windows short paths.
            root_alias=root/'..'/root.name
            with patch('docpilot.corpus.ROOT',root_alias),patch('docpilot.corpus.DATA',root_alias/'data'),patch('docpilot.corpus.get') as network:
                result=bootstrap(cache)
                self.assertEqual(result['chunks'],1)
                self.assertEqual(result['index_sha256'],recipe['expected_index_sha256'])
                self.assertEqual(bootstrap(cache)['status'],'already_prepared')
                network.assert_not_called()
            self.assertFalse((root/'evaluation/review_annotations.json').exists())

    def test_corrupt_cache_never_publishes_manifest(self):
        with tempfile.TemporaryDirectory() as folder:
            root,cache,_=self.fixture(folder);(cache/'guide.md').write_text('tampered')
            with patch('docpilot.corpus.ROOT',root),patch('docpilot.corpus.DATA',root/'data'):
                with self.assertRaises(ValueError):bootstrap(cache)
            self.assertFalse((root/'data/manifest.json').exists())

    def test_existing_different_corpus_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as folder:
            root,cache,_=self.fixture(folder);(root/'data').mkdir()
            path=root/'data/manifest.json';path.write_text('{"profile":"other"}')
            with patch('docpilot.corpus.ROOT',root),patch('docpilot.corpus.DATA',root/'data'):
                with self.assertRaises(ValueError):bootstrap(cache)
            self.assertEqual(path.read_text(),'{"profile":"other"}')

    def test_recipe_paths_cannot_escape_cache_or_target(self):
        for name in ('../.env','/absolute','C:/private','..\\private'):
            with self.subTest(name=name),self.assertRaises(ValueError):checked_path(Path.cwd(),name)
