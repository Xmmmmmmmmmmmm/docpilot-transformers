import unittest
from unittest.mock import patch
from docpilot.bilingual import BilingualSearcher, POLICY
from docpilot.retrieval import Searcher, GLOSSARY
from docpilot.vector import HybridSearcher
from docpilot.rewrite import retrieve


class BilingualTests(unittest.TestCase):
    def test_length_intent_breaks_equal_api_coverage_without_document_routing(self):
        docs=[{'id':'unrelated','title':'','heading':'','text':'tokenizer return_tensors cache','version':'v1'},
              {'id':'useful','title':'','heading':'','text':'tokenizer return_tensors uneven lengths padding','version':'v1'}]
        r=retrieve(BilingualSearcher(docs),'tokenizer 不等长 return_tensors','v1',{},allow_network=False,term_rerank=True)
        self.assertEqual(r['results'][0]['id'],'useful')
        self.assertEqual(r['ranking']['terms'],['return_tensors','tokenizer'])
        self.assertEqual(r['results'][0]['context_matched_terms'],['lengths','padding','uneven'])
        self.assertEqual(r['rewrite']['model_calls'],0)

    def test_length_intent_never_overrides_higher_original_api_coverage(self):
        docs=[{'id':'api','title':'','heading':'','text':'tokenizer return_tensors','version':'v1'},
              {'id':'context','title':'','heading':'','text':'padding uneven lengths','version':'v1'}]
        r=retrieve(BilingualSearcher(docs),'tokenizer 不等长 return_tensors','v1',{},allow_network=False,term_rerank=True)
        self.assertEqual(r['results'][0]['id'],'api')
        r=retrieve(BilingualSearcher(docs),'tokenizer 不等长 return_tensors','v1',{},expand=False,allow_network=False,term_rerank=True)
        self.assertEqual(r['ranking']['context_terms'],[])

    def setUp(self):
        self.docs=[{'id':'a','title':'Decode','heading':'','text':'batch_decode prompt generated','version':'v1'},
                   {'id':'b','title':'Cache','heading':'','text':'cache','version':'v1'},
                   {'id':'c','title':'Decode','heading':'','text':'batch_decode prompt generated','version':'v2'}]

    def test_declared_terms_add_candidates_without_changing_legacy_glossary(self):
        original=dict(GLOSSARY)
        q='怎样解码新生成的回复，不含提示词？'
        self.assertEqual(Searcher(self.docs).search(q,'v1')['results'],[])
        found=BilingualSearcher(self.docs).search(q,'v1')
        self.assertEqual([c['id'] for c in found['results']],['a'])
        self.assertEqual(found['lexical_expansion']['policy'],POLICY)
        self.assertNotIn('input_length',found['expanded_query'])
        self.assertEqual(GLOSSARY,original)
        self.assertEqual(Searcher(self.docs).search(q,'v1')['results'],[])

    def test_no_expand_disables_both_new_and_old_chinese_glossaries(self):
        result=BilingualSearcher(self.docs).search('解码提示词缓存','v1',expand=False)
        self.assertEqual(result['results'],[])
        self.assertEqual(result['lexical_expansion']['status'],'disabled')

    def test_without_new_terms_ranking_is_identical(self):
        old=Searcher(self.docs).search('cache','v1')
        new=BilingualSearcher(self.docs).search('cache','v1')
        self.assertEqual(old['results'],new['results'])
        self.assertEqual(new['lexical_expansion']['status'],'no_matches')

    def test_fusion_keeps_vector_query_original_and_preserves_version(self):
        queries=[]; docs=self.docs
        class FakeVector:
            def search(self,q,version,k=5):
                queries.append(q)
                return {'query_windows':1,'results':[docs[1]]}
        q='解码提示词'
        result=HybridSearcher(BilingualSearcher(self.docs),FakeVector()).search(q,'v1')
        self.assertEqual(queries,[q])
        self.assertTrue(all(c['version']=='v1' for c in result['results']))
        self.assertEqual(result['lexical_expansion']['model_calls'],0)

    def test_original_api_reranking_does_not_treat_translations_as_user_terms(self):
        with patch('docpilot.llm.urlopen') as api:
            r=retrieve(BilingualSearcher(self.docs),'batch_decode 怎样排除提示词？','v1',{},term_rerank=True)
            self.assertEqual(r['ranking']['terms'],['batch_decode'])
            self.assertEqual(r['rewrite']['model_calls'],0)
            api.assert_not_called()
