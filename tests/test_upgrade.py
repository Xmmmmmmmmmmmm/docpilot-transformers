import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from docpilot.upgrade import source_regions
from docpilot import corpus


class UpgradeTests(unittest.TestCase):
    def test_python_source_is_parsed_without_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'source.py'
            path.write_text('raise RuntimeError("must never run")\nclass GenerationConfig:\n    """Parameter docs.\n    top_p: test\n    """\n',encoding='utf-8')
            regions=source_regions(path)
            self.assertEqual(regions[0]['start'],3)
            self.assertEqual(regions[0]['end'],5)

    def test_region_offsets_preserve_original_source_lines(self):
        import json,hashlib
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);data=root/'data';data.mkdir()
            raw=b'ignored\nignored\n# API\n\nparameter docs\n\nignored\n'
            (data/'source.py').write_bytes(raw)
            manifest={'revision':'abc','version':'v1','files':[{'path':'src/source.py','local':'data/source.py',
                      'sha256':hashlib.sha256(raw).hexdigest(),'source_kind':'api_source_reference',
                      'regions':[{'start':3,'end':5,'title':'Selected docs'}]}]}
            (data/'manifest.json').write_text(json.dumps(manifest))
            with patch('docpilot.corpus.ROOT',root),patch('docpilot.corpus.DATA',data):
                chunks=corpus.build()
            self.assertTrue(all(c['start']>=3 and c['end']<=5 for c in chunks))
            self.assertEqual(chunks[0]['title'],'Selected docs')
            self.assertTrue(any('parameter docs' in c['text'] for c in chunks))
            serialized=(data/'index.json').read_bytes()
            self.assertEqual(serialized.count(b'\n'),serialized.count(b'\r\n'))
            self.assertNotIn(b'\r\r\n',serialized)

    def test_basic_sync_does_not_silently_reset_expanded_corpus(self):
        with tempfile.TemporaryDirectory() as directory:
            data=Path(directory)
            (data/'manifest.json').write_text('{"profile":"expanded"}')
            with patch('docpilot.corpus.DATA',data),patch('docpilot.corpus.get') as network:
                with self.assertRaises(ValueError):corpus.sync('a'*40)
                network.assert_not_called()
