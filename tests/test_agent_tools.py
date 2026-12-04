import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock,patch
from docpilot.agent_tools import Toolbox,ToolRejected
from docpilot.corpus import VERSION


class ToolTests(unittest.TestCase):
    def fixture(self,folder):
        root=Path(folder);data=root/'data';raw=data/'raw/api.py';raw.parent.mkdir(parents=True)
        raw.write_text('\n'.join('source line '+str(i) for i in range(1,101)),encoding='utf-8')
        revision='a'*40
        item={'path':'src/api.py','local':'data/raw/api.py','sha256':hashlib.sha256(raw.read_bytes()).hexdigest(),'regions':[{'start':1,'end':100}]}
        (data/'manifest.json').write_text(json.dumps({'version':VERSION,'revision':revision,'files':[item]}))
        source={'id':'parent','path':'src/api.py','start':50,'end':55,'title':'API','heading':'API','text':'section','version':VERSION,'revision':revision}
        box=Toolbox(Mock(),'bm25');box.add([source]);return root,data,raw,box

    def test_read_uses_verified_source_and_tracks_original_lines(self):
        with tempfile.TemporaryDirectory() as folder:
            root,data,raw,box=self.fixture(folder)
            with patch('docpilot.agent_tools.ROOT',root),patch('docpilot.agent_tools.DATA',data):
                items=box.execute('read_section',{'source_id':'parent','mode':'overview'})
            self.assertEqual((items[0]['start'],items[0]['end']),(1,60))
            self.assertEqual(items[0]['source_kind'],'verified_read_section')
            self.assertTrue(items[0]['url'].endswith('#L1-L60'))
            with self.assertRaises(ToolRejected):box.execute('read_section',{'source_id':'parent','mode':'overview'})

    def test_unknown_source_bad_ranges_and_hash_change_are_rejected(self):
        for variant in ('unknown','range','tampered','outside'):
            with self.subTest(variant=variant),tempfile.TemporaryDirectory() as folder:
                root,data,raw,box=self.fixture(folder)
                args={'source_id':'parent','mode':'range','start':1,'end':2}
                if variant=='unknown':args['source_id']='../../.env'
                if variant=='range':args['end']=61
                if variant=='tampered':raw.write_text('changed')
                if variant=='outside':
                    m=json.loads((data/'manifest.json').read_text());m['files'][0]['local']='.env'
                    (data/'manifest.json').write_text(json.dumps(m))
                with patch('docpilot.agent_tools.ROOT',root),patch('docpilot.agent_tools.DATA',data):
                    with self.assertRaises(ToolRejected):box.execute('read_section',args)

    def test_total_source_budget_does_not_truncate_or_accept_wrong_version(self):
        box=Toolbox(Mock(),'bm25')
        self.assertEqual(box.add([{'id':'x','text':'x'*18001,'version':VERSION}]),[])
        self.assertEqual(box.add([{'id':'v','text':'valid','version':'other'}]),[])
        self.assertEqual(box.sources,{})

    def test_long_valid_api_fragment_is_retained_under_total_budget(self):
        box=Toolbox(Mock(),'bm25')
        valid={'id':'api','text':'x'*7762,'version':VERSION}
        self.assertEqual(box.add([valid]),[valid])
        self.assertEqual(box.add([{'id':'large','text':'x'*11000,'version':VERSION}]),[])
        self.assertEqual(box.sources['api']['text'],valid['text'])
        self.assertEqual(box.exclusions[-1]['reason'],'evidence_budget_exceeded')
