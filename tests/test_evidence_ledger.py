import copy
import unittest
from docpilot.evidence_ledger import validate_items, route, final_answer, candidate_record

TEXT = 'Use this option only when the input has a known shape.'
SOURCES = {'s': {'text': TEXT}, 'other': {'text': 'Another source with different information.'}}


def point(status='supported', sid='s'):
    return {'id': 'p1', 'requirement': 'Explain the condition', 'aspect': 'condition',
            'status': status, 'evidence': [] if status == 'missing' else [{'source_id': sid, 'quote': TEXT}],
            'gap': '' if status == 'supported' else 'The exception is not documented'}


def final(p=None):
    p = p or point()
    return {'coverage': [p], 'claims': [] if p['status'] == 'missing' else [
        {'text': 'Use the option for a known input shape.', 'citations': ['s'], 'point_ids': ['p1']}],
        'limitations': [], 'insufficient_evidence': False}


class LedgerTests(unittest.TestCase):
    def test_quotes_are_bound_to_actual_source_with_whitespace_normalization(self):
        p = point(); p['evidence'][0]['quote'] = 'Use this option\nonly when the input'
        self.assertEqual(validate_items([p], SOURCES)[0]['id'], 'p1')
        for quote, sid in [('invented evidence not in the source', 's'), (TEXT, 'other'), (TEXT, 'unknown')]:
            bad = point(); bad['evidence'] = [{'source_id': sid, 'quote': quote}]
            with self.assertRaises(ValueError): validate_items([bad], SOURCES)

    def test_planned_requirements_cannot_be_renamed_dropped_or_replaced(self):
        original = [point(), {**point(), 'id': 'p2', 'requirement': 'Second requirement'}]
        for changed in ([point()], [point(), {**original[1], 'requirement': 'Easier requirement'}],
                        [point(), {**original[1], 'id': 'p3'}]):
            with self.assertRaises(ValueError): validate_items(changed, SOURCES, original)

    def test_status_evidence_and_gap_must_agree(self):
        for bad in ({**point(), 'gap': 'unresolved'}, {**point(), 'evidence': []},
                    {**point('missing'), 'gap': ''}, {**point(), 'aspect': 'other'}):
            with self.assertRaises(ValueError): validate_items([bad], SOURCES)

    def test_routes_only_target_unresolved_points(self):
        action = {'kind': 'search', 'point_id': 'p1', 'query': 'specific condition'}
        self.assertEqual(route(action, [point('missing')]), ('search_docs', {'query': 'specific condition'}))
        with self.assertRaises(ValueError): route(action, [point()])
        with self.assertRaises(ValueError): route({**action, 'point_id': 'unknown'}, [point('missing')])
        self.assertIsNone(route({'kind': 'answer'}, [point('missing')]))

    def test_gap_guard_downgrades_false_completion_without_new_model_request(self):
        answer, points, guarded = final_answer(final(point('partial')), SOURCES, [point('partial')])
        self.assertTrue(guarded); self.assertTrue(answer['insufficient_evidence'])
        self.assertIn('[p1]', answer['limitations'][-1])
        self.assertEqual(answer['claim_evidence_map'][0]['point_ids'], ['p1'])

    def test_all_declared_gaps_survive_limitations_limit(self):
        points = [{**point('missing'), 'id': f'p{i}', 'gap': str(i)*160} for i in range(6)]
        payload = {'coverage': points, 'claims': [], 'limitations': ['old']*4, 'insufficient_evidence': False}
        answer, _, _ = final_answer(payload, SOURCES, points)
        self.assertLessEqual(len(answer['limitations']), 4)
        for p in points: self.assertIn(p['gap'], ' '.join(answer['limitations']))

    def test_claim_cannot_borrow_another_point_or_omit_a_supported_point(self):
        payload = final(); payload['claims'][0]['citations'] = ['other']
        with self.assertRaises(ValueError): final_answer(payload, SOURCES, [point()])
        payload = final(); payload['claims'] = []
        with self.assertRaises(ValueError): final_answer(payload, SOURCES, [point()])
        payload = final(); payload['claims'][0]['point_ids'] = ['unknown']
        with self.assertRaises(ValueError): final_answer(payload, SOURCES, [point()])

    def test_quote_checks_do_not_pretend_to_establish_semantic_entailment(self):
        payload = final(); payload['claims'][0]['text'] = 'A semantically wrong claim still needs explicit review.'
        answer, _, _ = final_answer(payload, SOURCES, [point()])
        self.assertEqual(answer['claims'][0]['text'], payload['claims'][0]['text'])

    def test_compact_updates_keep_immutable_requirements_and_unmentioned_gaps(self):
        original=[point('partial'),{**point('missing'),'id':'p2','requirement':'Another requirement'}]
        p=point()
        payload=final();payload['coverage']=[{k:p[k] for k in ('id','status','evidence','gap')}]
        answer,points,_=final_answer(payload,SOURCES,original)
        self.assertEqual(points[0]['requirement'],original[0]['requirement'])
        self.assertEqual(points[1]['status'],'missing')
        self.assertTrue(answer['insufficient_evidence'])
        self.assertIn('[p2]',answer['limitations'][-1])

    def test_omitted_updates_reuse_prior_ledger_without_losing_gaps(self):
        payload=final(point('partial'));del payload['coverage']
        answer,_,guarded=final_answer(payload,SOURCES,[point('partial')])
        self.assertTrue(guarded);self.assertTrue(answer['insufficient_evidence'])

    def test_candidate_audit_excludes_reasoning_and_arbitrary_fields(self):
        payload=final();payload['reasoning_content']='not recorded'
        payload['claims'][0]['reasoning']='not recorded'
        payload['coverage'][0]['arbitrary']='not recorded'
        recorded=candidate_record(payload)
        self.assertNotIn('not recorded',str(recorded))
