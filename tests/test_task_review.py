import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from docpilot import task_review as t


class TaskReviewTests(unittest.TestCase):
    def records(self):
        data=json.loads(t.ASSESSMENTS.read_text(encoding='utf-8'))
        entry=copy.deepcopy(data['reviews'][0])
        row={key:entry[key] for key in ('case_id','run_id','run_sha256')}
        return data,entry,row

    def test_real_saved_reviews_keep_both_dimensions_and_no_model_calls(self):
        r=t.score()
        self.assertEqual(r['api_calls'],0)
        self.assertEqual(r['outcomes'],{'partial':3,'solved':2,'unresolved':3,'correct_refusal':2})
        self.assertEqual(r['original_strict_review']['variants']['fixed']['task_passed'],5)
        self.assertTrue(r['not_a_model_improvement'])

    def test_hash_mismatch_rejected(self):
        _,entry,row=self.records();entry['run_sha256']='wrong'
        with self.assertRaises(ValueError):t.validate_entry(entry,row,{}, {'claims':[{}]})

    def test_material_risk_cannot_be_fully_solved(self):
        _,entry,row=self.records();entry['outcome']='solved'
        with self.assertRaises(ValueError):t.validate_entry(entry,row,{}, {'claims':[{}]})

    def test_unanswered_in_scope_case_is_not_a_scope_refusal(self):
        _,entry,row=self.records();entry['outcome']='correct_refusal'
        with self.assertRaises(ValueError):t.validate_entry(entry,row,{'expected_behavior':'answer'}, {'claims':[]})

    def test_confirmed_major_error_requires_specific_evidence(self):
        _,entry,row=self.records();entry['error_impact']='major_confirmed'
        with self.assertRaises(ValueError):t.validate_entry(entry,row,{}, {'claims':[{}]})

    def test_pending_labels_not_scored_and_duplicates_rejected(self):
        data,_,_=self.records()
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'reviews.json'
            data['reviews'][0]['approved']=False
            path.write_text(json.dumps(data),encoding='utf-8')
            with patch.object(t,'ASSESSMENTS',path):
                self.assertEqual(t.score()['reviewed'],9)
            data['reviews'].append(data['reviews'][0])
            path.write_text(json.dumps(data),encoding='utf-8')
            with patch.object(t,'ASSESSMENTS',path),self.assertRaises(ValueError):t.score()

    def test_report_preserves_posthoc_status_and_checks_output_path(self):
        text=t.report()
        self.assertIn('不是模型效果提升',text)
        self.assertIn('potentially_material',text)
        with self.assertRaises(ValueError):t.report(output='.env')
