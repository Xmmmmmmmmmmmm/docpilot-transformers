import copy
import unittest
from docpilot.prospective import source_audit,evidence_hits


class ProspectiveTests(unittest.TestCase):
    def fixtures(self):
        audit={'version':'v1','revision':'commit'}
        span=lambda path,a,b:{'path':path,'start':a,'end':b}
        case={'points':[{'id':'p1','availability':'available','acceptable_groups':[
            [span('a',10,12),span('b',20,22)],[span('c',30,32)]]},
            {'id':'gap','availability':'unavailable','acceptable_groups':[]}]}
        source=lambda path,a,b:{'path':path,'start':a,'end':b,'version':'v1','revision':'commit'}
        return audit,case,source

    def test_all_spans_of_one_alternative_must_be_covered(self):
        a,c,s=self.fixtures()
        self.assertEqual(evidence_hits({'results':[s('a',9,13)]},c,a)['hit_points'],0)
        self.assertEqual(evidence_hits({'results':[s('a',9,13),s('b',19,23)]},c,a)['hit_points'],1)
        self.assertEqual(evidence_hits({'results':[s('c',29,33)]},c,a)['hit_points'],1)

    def test_partial_line_overlap_or_wrong_version_does_not_count(self):
        a,c,s=self.fixtures();wrong={**s('c',29,33),'version':'other'}
        self.assertEqual(evidence_hits({'results':[wrong,s('c',30,31)]},c,a)['hit_points'],0)

    def test_scope_gaps_are_excluded_instead_of_given_free_hits(self):
        a,c,s=self.fixtures();r=evidence_hits({'results':[]},c,a)
        self.assertEqual(r['eligible_points'],1);self.assertEqual(r['hit_points'],0)
        self.assertIsNone(r['rows'][1]['hit'])

    def test_top_five_limit_applies_to_original_candidates(self):
        a,c,s=self.fixtures()
        r=evidence_hits({'results':[s('other',1,40)]*5+[s('c',29,33)]},c,a)
        self.assertEqual(r['hit_points'],0)

    def test_audit_is_bound_to_frozen_cases_and_verified_raw_spans(self):
        audit,sha=source_audit()
        self.assertEqual(len(audit['rows']),10);self.assertEqual(len(sha),64)
        self.assertTrue(audit['created_before_prospective_model_runs'])
