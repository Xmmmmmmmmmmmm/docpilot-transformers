import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from docpilot.context import supplement
from docpilot.corpus import split_markdown


class ContextTests(unittest.TestCase):
    def fixture(self, folder):
        root = Path(folder); data=root/'data'; raw=data/'raw'
        raw.mkdir(parents=True)
        text='"""\nIntroduction\n<Tip>\ncondition matters\n</Tip>\n\n'+'parameter details '*8
        path=raw/'api.py'; path.write_text(text,encoding='utf-8')
        _, parts=split_markdown(text,max_chars=100)
        intro={'id':'intro','path':'src/api.py','start':parts[0][0],'end':parts[0][1],
               'text':parts[0][3],'version':'v1','revision':'rev','source_kind':'api_source_reference'}
        hit={**intro,'id':'hit','start':parts[1][0],'end':parts[1][1],'text':parts[1][3]}
        manifest={'version':'v1','revision':'rev','files':[{'path':'src/api.py','local':'data/raw/api.py',
                  'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'source_kind':'api_source_reference',
                  'regions':[{'start':1,'end':len(text.splitlines())}]}]}
        (data/'manifest.json').write_text(json.dumps(manifest))
        return root,data,path,manifest,intro,hit

    def test_verified_mdx_intro_is_added_without_reordering_or_mutating_baseline(self):
        with tempfile.TemporaryDirectory() as folder:
            root,data,path,m,intro,hit=self.fixture(folder)
            result={'version':'v1','mode':'hybrid','results':[hit]}
            # Fixture uses a smaller corpus chunk boundary; rebuild with the same setting.
            original_split=split_markdown
            with patch('docpilot.context.ROOT',root),patch('docpilot.context.DATA',data), \
                 patch('docpilot.context.split_markdown',side_effect=lambda t:original_split(t,max_chars=100)), \
                 patch('docpilot.llm.urlopen') as api:
                out=supplement(result,[intro,hit])
            self.assertEqual([c['id'] for c in out['results']],['hit','intro'])
            self.assertEqual(result['results'],[hit])
            self.assertEqual(out['context_read']['status'],'applied')
            self.assertNotIn('<Tip>',out['results'][1]['text'])
            self.assertEqual(out['results'][1]['context_parent_id'],'hit')
            api.assert_not_called()

    def test_tampered_raw_or_outside_path_never_adds_context(self):
        for mode in ('tamper','outside'):
            with self.subTest(mode=mode),tempfile.TemporaryDirectory() as folder:
                root,data,path,m,intro,hit=self.fixture(folder)
                if mode=='tamper':path.write_text('changed')
                else:
                    m['files'][0]['local']='.env'
                    (data/'manifest.json').write_text(json.dumps(m))
                with patch('docpilot.context.ROOT',root),patch('docpilot.context.DATA',data):
                    out=supplement({'version':'v1','mode':'hybrid','results':[hit]},[intro,hit])
                self.assertEqual(out['results'],[hit])
                self.assertTrue(out['context_read']['warnings'])

    def test_missing_manifest_and_version_mismatch_fall_back(self):
        with tempfile.TemporaryDirectory() as folder:
            root,data,path,m,intro,hit=self.fixture(folder)
            with patch('docpilot.context.ROOT',root),patch('docpilot.context.DATA',data):
                for version in ('wrong','v1'):
                    if version=='v1':(data/'manifest.json').unlink()
                    out=supplement({'version':version,'mode':'hybrid','results':[hit]},[intro,hit])
                    self.assertEqual(out['context_read']['status'],'failed')
                    self.assertEqual(out['results'],[hit])

    def test_budget_does_not_slice_context_and_duplicate_is_skipped(self):
        with tempfile.TemporaryDirectory() as folder:
            root,data,path,m,intro,hit=self.fixture(folder)
            with patch('docpilot.context.ROOT',root),patch('docpilot.context.DATA',data):
                with patch('docpilot.context.MAX_CHARS',1):
                    out=supplement({'version':'v1','mode':'hybrid','results':[hit]},[intro,hit])
                self.assertIn('context_budget_exceeded',out['context_read']['warnings'])
                out=supplement({'version':'v1','mode':'hybrid','results':[intro,hit]},[intro,hit])
                self.assertEqual(out['context_read']['added_ids'],[])
                self.assertEqual(out['results'],[intro,hit])

    def test_two_addition_limit_even_with_three_matching_api_files(self):
        with tempfile.TemporaryDirectory() as folder:
            root,data,path,m,intro,hit=self.fixture(folder)
            entries,chunks,hits=[],[],[]
            for n in range(3):
                new_raw=data/'raw'/f'api{n}.py';new_raw.write_bytes(path.read_bytes())
                name=f'src/api{n}.py'
                entries.append({**m['files'][0],'path':name,'local':f'data/raw/api{n}.py'})
                chunks.extend([{**intro,'id':f'intro{n}','path':name},{**hit,'id':f'hit{n}','path':name}])
                hits.append(chunks[-1])
            (data/'manifest.json').write_text(json.dumps({**m,'files':entries}))
            original_split=split_markdown
            with patch('docpilot.context.ROOT',root),patch('docpilot.context.DATA',data), \
                 patch('docpilot.context.split_markdown',side_effect=lambda t:original_split(t,max_chars=100)):
                out=supplement({'version':'v1','mode':'hybrid','results':hits},chunks)
            self.assertEqual(out['results'][:3],hits)
            self.assertEqual(out['context_read']['added_ids'],['intro0','intro1'])

    def test_wrong_revision_or_tampered_indexed_intro_is_rejected(self):
        for change in ('revision','text'):
            with self.subTest(change=change),tempfile.TemporaryDirectory() as folder:
                root,data,path,m,intro,hit=self.fixture(folder)
                if change=='revision':hit={**hit,'revision':'other'}
                else:intro={**intro,'text':'invented content'}
                with patch('docpilot.context.ROOT',root),patch('docpilot.context.DATA',data):
                    out=supplement({'version':'v1','mode':'hybrid','results':[hit]},[intro,hit])
                self.assertEqual(out['results'],[hit])
                self.assertTrue(out['context_read']['warnings'])
