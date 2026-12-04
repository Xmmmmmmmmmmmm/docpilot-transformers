import unittest
import tempfile
import json
from pathlib import Path
from unittest.mock import patch
from docpilot.review import validate, evidence_metrics, source


class ReviewTests(unittest.TestCase):
    def annotation(self):
        return {'approved': True, 'answerable': True, 'reviewer': 'tester', 'answer_points': 'answer',
                'evidence': [{'path': 'doc.md', 'start': 5, 'end': 9}], 'notes': ''}

    def test_file_match_without_line_support_is_not_a_hit(self):
        r = evidence_metrics([{'path': 'doc.md', 'start': 20, 'end': 30}], self.annotation()['evidence'])
        self.assertFalse(r['any_evidence_hit_at_5'])
        self.assertEqual(r['evidence_recall_at_5'], 0)

    def test_complete_span_required(self):
        r = evidence_metrics([{'path': 'doc.md', 'start': 1, 'end': 8}], self.annotation()['evidence'])
        self.assertFalse(r['any_evidence_hit_at_5'])
        r = evidence_metrics([{'path': 'doc.md', 'start': 1, 'end': 10}], self.annotation()['evidence'])
        self.assertTrue(r['any_evidence_hit_at_5'])

    def test_partial_evidence_recall(self):
        evidence = self.annotation()['evidence'] + [{'path': 'other.md', 'start': 1, 'end': 2}]
        r = evidence_metrics([{'path': 'doc.md', 'start': 1, 'end': 10}], evidence)
        self.assertEqual(r['evidence_recall_at_5'], .5)

    def test_invalid_annotation_cannot_be_approved(self):
        for change in ({'reviewer': ''}, {'evidence': []}, {'answer_points': ''},
                       {'evidence': [{'path': 'doc.md', 'start': 5, 'end': 50}]},
                       {'evidence': [{'path': '../.env', 'start': 1, 'end': 2}]}):
            with self.assertRaises(ValueError):
                validate({**self.annotation(), **change}, {'doc.md': 10})

    def test_unanswerable_needs_reason_and_no_evidence(self):
        a = {**self.annotation(), 'answerable': False, 'evidence': [], 'notes': 'out of scope'}
        validate(a, {'doc.md': 10})
        with self.assertRaises(ValueError):
            validate({**a, 'notes': ''}, {'doc.md': 10})

    def test_draft_can_be_saved_without_fake_labels(self):
        validate({'approved': False, 'answerable': True, 'evidence': [], 'reviewer': '',
                  'answer_points': '', 'notes': ''}, {'doc.md': 10})

    def test_read_source_cannot_access_arbitrary_files(self):
        with patch('docpilot.review.read', return_value={'files': [{'path': 'doc.md'}]}):
            with self.assertRaises(ValueError):
                source('../../.env')

    def test_unreviewed_cases_are_not_scored(self):
        from docpilot.review import score
        tasks = {'identity': {}, 'tasks': [{'id': 'a', 'candidates': {}}]}
        with patch('docpilot.review.state', return_value=(tasks, {'annotations': {}})), \
             patch('docpilot.review.sources', return_value=[]), patch('docpilot.review.write'):
            report = score()
            self.assertEqual(report['approved'], 0)
            self.assertEqual(report['pending'], 1)
            self.assertIsNone(report['variants']['vector']['any_evidence_hit_at_5'])

    def test_save_and_score_roundtrip_and_stale_identity(self):
        from docpilot.review import save, score, digest
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            data = root / 'data'
            data.mkdir()
            (root/'evaluation').mkdir()
            (root/'evaluation/dev_v2.jsonl').write_text('{}')
            (data/'index.json').write_text('[]')
            (data/'doc.md').write_text('\n'.join('line' for _ in range(10)))
            (data/'manifest.json').write_text(json.dumps({'files': [{'path': 'doc.md', 'local': 'data/doc.md', 'sha256': digest(data/'doc.md')}]}))
            identity = {'corpus_sha256': digest(data/'index.json'), 'dataset_sha256': digest(root/'evaluation/dev_v2.jsonl')}
            candidates = {mode: [{'path': 'doc.md', 'start': 1, 'end': 10}] for mode in ('bm25_glossary','vector','hybrid_rrf')}
            tasks = data/'tasks.json'
            annotations = root/'evaluation/annotations.json'
            tasks.write_text(json.dumps({'identity': identity, 'tasks': [{'id': 'a', 'candidates': candidates}]}))
            annotations.write_text(json.dumps({'identity': identity, 'annotations': {}}))
            with patch('docpilot.review.ROOT', root), patch('docpilot.review.DATA', data), \
                 patch('docpilot.review.TASKS', tasks), patch('docpilot.review.ANNOTATIONS', annotations):
                save({'id': 'a', 'identity': identity, **self.annotation()})
                self.assertTrue(json.loads(annotations.read_text())['annotations']['a']['approved'])
                self.assertEqual(score()['variants']['vector']['any_evidence_hit_at_5'], 1)
                with self.assertRaises(ValueError):
                    save({'id': 'a', 'identity': {}, **self.annotation()})
