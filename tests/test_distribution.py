import hashlib
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
from docpilot.distribution import restore_demo,package,reject_secrets


class DistributionTests(unittest.TestCase):
    def fixture(self,folder):
        root=Path(folder);(root/'evaluation').mkdir();(root/'examples/recorded/runs').mkdir(parents=True)
        cases=root/'evaluation/answer_cases.jsonl';reviews=root/'evaluation/answer_reviews.json'
        cases.write_text('{}');reviews.write_text('{}')
        rid='a'*32;body=json.dumps({'run_id':rid,'answer':'historical'}).encode()
        (root/'examples/recorded/runs'/(rid+'.json')).write_bytes(body)
        manifest={'cases_sha256':hashlib.sha256(cases.read_bytes()).hexdigest(),
                  'reviews_sha256':hashlib.sha256(reviews.read_bytes()).hexdigest(),
                  'files':[{'path':'runs/'+rid+'.json','sha256':hashlib.sha256(body).hexdigest()}]}
        (root/'examples/recorded/manifest.json').write_text(json.dumps(manifest))
        return root,rid,manifest

    def test_restore_verifies_recordings_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as folder:
            root,rid,_=self.fixture(folder)
            with patch('docpilot.distribution.ROOT',root),patch('docpilot.llm.urlopen') as api:
                self.assertEqual(restore_demo()['restored'],1)
                self.assertEqual(restore_demo()['api_calls'],0)
                api.assert_not_called()
            self.assertEqual(json.loads((root/'runs'/(rid+'.json')).read_text())['answer'],'historical')

    def test_restore_refuses_changed_local_artifacts_and_unsafe_paths(self):
        with tempfile.TemporaryDirectory() as folder:
            root,rid,manifest=self.fixture(folder);(root/'runs').mkdir()
            local=root/'runs'/(rid+'.json');local.write_text('private local data')
            with patch('docpilot.distribution.ROOT',root):
                with self.assertRaises(ValueError):restore_demo()
                manifest['files'][0]['path']='runs/../../.env'
                (root/'examples/recorded/manifest.json').write_text(json.dumps(manifest))
                with self.assertRaises(ValueError):restore_demo()
            self.assertEqual(local.read_text(),'private local data')

    def test_package_excludes_local_keys_raw_data_and_runtime(self):
        with tempfile.TemporaryDirectory() as folder:
            root,_,_=self.fixture(folder)
            for name in ('README.md','LICENSE','.env.example','evaluation/corpus_recipe.json'):(root/name).write_text('safe')
            (root/'.env').write_text('private');(root/'data').mkdir();(root/'data/private').write_text('private')
            (root/'.venv').mkdir();(root/'.venv/private').write_text('private')
            with patch('docpilot.distribution.ROOT',root),patch('docpilot.distribution.reject_secrets'):
                result=package()
            with zipfile.ZipFile(result['archive']) as archive:
                names=archive.namelist()
            self.assertIn('README.md',names)
            self.assertFalse(any(n=='.env' or n.startswith(('data/','.venv/','runs/','.git/')) for n in names))

    def test_known_credential_is_rejected_without_echoing_it(self):
        with patch('docpilot.service.settings',return_value={'DOCPILOT_API_KEY':'test-live-credential'}):
            with self.assertRaises(ValueError) as caught:reject_secrets(b'prefix test-live-credential suffix')
        self.assertNotIn('test-live-credential',str(caught.exception))
