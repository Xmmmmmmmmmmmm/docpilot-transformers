import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from docpilot.answer_review import validate_review, acceptance_outcome, answer_variant
from docpilot.review import digest


class AnswerReviewTests(unittest.TestCase):
    def test_retrieval_experiment_is_not_merged_into_original_answer_baseline(self):
        base={'generation_prompt_version':'grounded-claims-v2'}
        self.assertEqual(answer_variant(base),'grounded-claims-v2')
        self.assertEqual(answer_variant({**base,'lexical_expansion':{'policy':'zh_generation_terms_v2'}}),
                         'grounded-claims-v2+zh_generation_terms_v2')

    def fixture(self, folder):
        rid = 'a'*32
        path = Path(folder)/'runs'/(rid+'.json')
        path.parent.mkdir()
        path.write_text('{}')
        case = {'query': 'question', 'expected_behavior': 'answer', 'required_points': [{'id': 'point'}]}
        result = {'query': 'question', 'answer': 'actual text', 'status': 'generated', 'citations': ['a','b'],
                  'claims': [{'text':'actual text','citations':['a']}],
                  'results':[{'id':'a','start':10,'end':20},{'id':'b','start':30,'end':40}]}
        review = {'run_id': rid, 'run_sha256': digest(path), 'approved': True, 'task_pass': True,
                  'reviewer': 'assistant test', 'notes':'explicit review', 'review_scope':'all_structured_claims',
                  'point_checks':[{'id':'point','status':'covered','note':'reason'}],
                  'claim_reviews':[{'quote':'actual text','judgement':'supported','note':'matched source',
                                    'evidence':[{'source_id':'a','start':12,'end':13}]}]}
        return path, case, result, review

    def test_changed_run_or_invented_quote_invalidates_review(self):
        with tempfile.TemporaryDirectory() as folder, patch('docpilot.answer_review.ROOT',Path(folder)):
            path, case, result, review = self.fixture(folder)
            validate_review(review,case,result)
            bad = copy.deepcopy(review)
            bad['claim_reviews'][0]['quote']='invented'
            with self.assertRaises(ValueError):validate_review(bad,case,result)
            path.write_text('{"changed":true}')
            with self.assertRaises(ValueError):validate_review(review,case,result)

    def test_own_citation_and_line_bounds_are_required(self):
        with tempfile.TemporaryDirectory() as folder, patch('docpilot.answer_review.ROOT',Path(folder)):
            _, case, result, review = self.fixture(folder)
            for span in ({'source_id':'a','start':9,'end':13},
                         {'source_id':'b','start':32,'end':33}):
                bad=copy.deepcopy(review);bad['claim_reviews'][0]['evidence']=[span]
                with self.assertRaises(ValueError):validate_review(bad,case,result)

    def test_missing_requirement_or_partial_support_cannot_pass(self):
        with tempfile.TemporaryDirectory() as folder, patch('docpilot.answer_review.ROOT',Path(folder)):
            _, case, result, review = self.fixture(folder)
            for field in ('omit','partial'):
                bad=copy.deepcopy(review)
                if field=='omit':bad['point_checks']=[]
                else:bad['claim_reviews'][0]['judgement']='partial'
                with self.assertRaises(ValueError):validate_review(bad,case,result)

    def test_safe_partial_and_correct_refusal_are_not_full_answers(self):
        review={'task_pass':True}; result={'insufficient_evidence':True}
        self.assertEqual(acceptance_outcome(review,{'expected_behavior':'partial_or_refuse'},result),'safe_partial')
        self.assertEqual(acceptance_outcome(review,{'expected_behavior':'refuse'},result),'correct_refusal')
        self.assertEqual(acceptance_outcome({'task_pass':False},{'expected_behavior':'answer'},result),'not_passed')
        self.assertEqual(acceptance_outcome(review,{'expected_behavior':'answer'},{'insufficient_evidence':False}),'supported_answer')

    def test_required_complete_answer_cannot_pass_with_insufficient_evidence(self):
        with tempfile.TemporaryDirectory() as folder, patch('docpilot.answer_review.ROOT',Path(folder)):
            _, case, result, review=self.fixture(folder)
            result['insufficient_evidence']=True
            with self.assertRaises(ValueError):validate_review(review,case,result)

    def test_partial_answer_permission_does_not_allow_ungrounded_claim(self):
        with tempfile.TemporaryDirectory() as folder, patch('docpilot.answer_review.ROOT',Path(folder)):
            _, case, result, review=self.fixture(folder)
            case['expected_behavior']='partial_or_refuse';result['insufficient_evidence']=True
            review['claim_reviews'][0]['judgement']='partial'
            with self.assertRaises(ValueError):validate_review(review,case,result)

    def test_auxiliary_source_is_verified_without_becoming_a_generated_citation(self):
        import json
        with tempfile.TemporaryDirectory() as folder, patch('docpilot.answer_review.ROOT',Path(folder)), \
             patch('docpilot.answer_review.DATA',Path(folder)/'data'), \
             patch('docpilot.answer_review.read_source',return_value={'lines':['a','b','c']}) as reader:
            _,case,result,review=self.fixture(folder)
            data=Path(folder)/'data';data.mkdir()
            (data/'manifest.json').write_text(json.dumps({'files':[{'path':'src/api.py','sha256':'verified'}]}))
            review['auxiliary_verification']={'path':'src/api.py','sha256':'verified','spans':[{'start':1,'end':2}]}
            validate_review(review,case,result)
            reader.assert_called_once_with('src/api.py')
            self.assertNotIn('src/api.py',result['citations'])
            reader.reset_mock();review['auxiliary_verification']['path']='.env'
            with self.assertRaises(ValueError):validate_review(review,case,result)
            reader.assert_not_called()
