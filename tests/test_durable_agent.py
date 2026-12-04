import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from docpilot.durable_agent import DurableAgent, available
from docpilot.durable_store import DurableError, run_lock
from test_agent import SOURCE, CONFIG, answer, tool, FakeAssistant


class SimulatedCrash(BaseException):
    pass


@unittest.skipUnless(available(), 'Optional requirements-agent.txt not installed')
class DurableTests(unittest.TestCase):
    def make(self, folder, completion, config=None, **kwargs):
        return DurableAgent(FakeAssistant(), completion, config or CONFIG,
                            Path(folder)/'sessions.sqlite3', **kwargs)

    def test_restart_continues_without_repeating_search_and_accumulates_usage(self):
        with tempfile.TemporaryDirectory() as folder:
            model=Mock(side_effect=[tool('search_docs',{'query':'specific term'}),answer()])
            first=self.make(folder,model).start('question',pause_after_tool=True)
            self.assertEqual(first['status'],'agent_paused')
            self.assertEqual(first['agent']['counters']['searches'],2)
            second=self.make(folder,model).resume(first['run_id'])
            self.assertEqual(second['status'],'generated')
            self.assertEqual(second['model_calls'],2)
            self.assertEqual(second['agent']['counters']['searches'],2)
            self.assertEqual(second['usage']['total_tokens'],15)
            self.assertEqual(second['actual_model_api_calls'],0)

    def test_repeated_resume_of_finished_run_makes_no_additional_request(self):
        with tempfile.TemporaryDirectory() as folder:
            first=self.make(folder,Mock(return_value=answer())).start('question')
            model=Mock(side_effect=AssertionError('No request expected'))
            repeated=self.make(folder,model).resume(first['run_id'])
            model.assert_not_called()
            self.assertEqual(repeated['claims'],first['claims'])
            self.assertFalse(repeated['durable']['resumable'])

    def test_inspection_never_executes_a_pending_model(self):
        with tempfile.TemporaryDirectory() as folder:
            first=self.make(folder,Mock(return_value=tool('search_docs',{'query':'specific'}))).start('question',pause_after_tool=True)
            model=Mock(side_effect=AssertionError('No request expected'))
            inspected=self.make(folder,model).inspect(first['run_id'])
            model.assert_not_called();self.assertEqual(inspected['model_calls'],1)

    def test_request_limit_is_not_reset_by_resume(self):
        with tempfile.TemporaryDirectory() as folder:
            first=self.make(folder,Mock(return_value=tool('search_docs',{'query':'specific'}))).start('question',max_model_calls=2,pause_after_tool=True)
            model=Mock(return_value=tool('search_docs',{'query':'another term'}))
            ended=self.make(folder,model).resume(first['run_id'])
            self.assertEqual(model.call_count,1)
            self.assertEqual(model.call_args.kwargs['tool_choice'],'none')
            self.assertEqual(ended['model_calls'],2)
            self.assertEqual(ended['agent']['counters']['searches'],2)
            self.assertEqual(ended['agent']['termination_reason'],'invalid_tool_batch')

    def test_in_flight_crash_blocks_new_model_request(self):
        with tempfile.TemporaryDirectory() as folder:
            model=Mock(side_effect=SimulatedCrash())
            agent=self.make(folder,model);rid='a'*32
            with self.assertRaises(SimulatedCrash):agent.start('question',run_id=rid)
            retry=Mock(side_effect=AssertionError('Must not retry'))
            result=self.make(folder,retry).resume(rid)
            retry.assert_not_called()
            self.assertEqual(result['status'],'blocked_uncertain_request')
            self.assertEqual(result['durable']['uncertain_requests'],[1])
            self.assertFalse(result['durable']['resumable'])

    def test_saved_response_after_crash_is_reused_without_duplicate_usage(self):
        with tempfile.TemporaryDirectory() as folder:
            model=Mock(side_effect=[tool('search_docs',{'query':'specific'}),answer()])
            def crash(sequence):raise SimulatedCrash()
            rid='b'*32
            with self.assertRaises(SimulatedCrash):self.make(folder,model,after_response=crash).start('question',run_id=rid,pause_after_tool=True)
            paused=self.make(folder,model).resume(rid)
            self.assertEqual(paused['status'],'agent_paused');self.assertEqual(model.call_count,1)
            final=self.make(folder,model).resume(rid)
            self.assertEqual(final['status'],'generated');self.assertEqual(model.call_count,2)
            self.assertEqual(final['usage']['total_tokens'],15)
            self.assertTrue(any(e['event']=='cached_response_reused' for e in final['agent']['events']))

    def test_identity_changes_reject_before_resuming(self):
        with tempfile.TemporaryDirectory() as folder:
            first=self.make(folder,Mock(return_value=tool('search_docs',{'query':'specific'}))).start('question',pause_after_tool=True)
            for changed in ({**CONFIG,'DOCPILOT_MODEL':'different'},
                            {**CONFIG,'DOCPILOT_BASE_URL':'https://another.invalid/v1'}):
                model=Mock()
                with self.assertRaises(DurableError):self.make(folder,model,changed).resume(first['run_id'])
                model.assert_not_called()
            agent=self.make(folder,Mock());identity=agent._identity()
            with patch.object(agent,'_identity',return_value={**identity,'corpus_sha256':'changed'}),self.assertRaises(DurableError):
                agent.resume(first['run_id'])

    def test_rotating_key_does_not_change_identity_or_persist_credentials(self):
        with tempfile.TemporaryDirectory() as folder:
            first=self.make(folder,Mock(return_value=tool('search_docs',{'query':'specific'}))).start('question',pause_after_tool=True)
            rotated={**CONFIG,'DOCPILOT_API_KEY':'rotated-secret-never-checkpointed'}
            final=self.make(folder,Mock(return_value=answer()),rotated).resume(first['run_id'])
            self.assertEqual(final['status'],'generated')
            for path in Path(folder).glob('sessions.sqlite3*'):
                raw=path.read_bytes()
                self.assertNotIn(CONFIG['DOCPILOT_API_KEY'].encode(),raw)
                self.assertNotIn(rotated['DOCPILOT_API_KEY'].encode(),raw)

    def test_known_failure_is_terminal_and_error_text_not_stored(self):
        from docpilot.llm import ModelError
        with tempfile.TemporaryDirectory() as folder:
            first=self.make(folder,Mock(side_effect=ModelError('fake-secret',code='timeout'))).start('question')
            model=Mock()
            final=self.make(folder,model).resume(first['run_id'])
            model.assert_not_called();self.assertEqual(final['status'],'agent_failed')
            for path in Path(folder).glob('sessions.sqlite3*'):
                self.assertNotIn(b'fake-secret',path.read_bytes())

    def test_invalid_tool_does_not_execute_and_recovers_to_final(self):
        with tempfile.TemporaryDirectory() as folder:
            first=self.make(folder,Mock(return_value=tool('run_shell',{'command':'ignored'}))).start('question',pause_after_tool=True)
            self.assertEqual(first['agent']['counters']['tool_rejections'],1)
            self.assertEqual(first['agent']['counters']['searches'],1)
            model=Mock(return_value=answer(insufficient=True))
            final=self.make(folder,model).resume(first['run_id'])
            self.assertEqual(model.call_args.kwargs['tool_choice'],'none')
            self.assertEqual(final['status'],'insufficient_evidence')

    def test_single_process_run_lock_rejects_overlapping_resume(self):
        with tempfile.TemporaryDirectory() as folder:
            agent=self.make(folder,Mock(return_value=tool('search_docs',{'query':'specific'})))
            first=agent.start('question',pause_after_tool=True)
            with run_lock(agent.database,first['run_id']),self.assertRaises(DurableError):
                agent.resume(first['run_id'])

    def test_live_transport_cannot_resume_fixture_and_ids_are_validated(self):
        with tempfile.TemporaryDirectory() as folder:
            first=self.make(folder,Mock(return_value=answer())).start('question')
            live=DurableAgent(config=CONFIG,database=Path(folder)/'sessions.sqlite3')
            with self.assertRaises(DurableError):live.resume(first['run_id'])
            with self.assertRaises(DurableError):live.inspect('../.env')

    def test_provider_reasoning_is_not_journaled(self):
        with tempfile.TemporaryDirectory() as folder:
            response={**answer(),'reasoning_content':'hidden-trace-never-store',
                      'message':{'reasoning_content':'hidden-trace-never-store'}}
            self.make(folder,Mock(return_value=response)).start('question')
            for path in Path(folder).glob('sessions.sqlite3*'):
                self.assertNotIn(b'hidden-trace-never-store',path.read_bytes())

    def test_known_credential_in_response_is_rejected_before_checkpointing(self):
        with tempfile.TemporaryDirectory() as folder:
            result=self.make(folder,Mock(return_value={'content':CONFIG['DOCPILOT_API_KEY'],'tool_calls':[]})).start('question')
            self.assertEqual(result['status'],'agent_failed')
            for path in Path(folder).glob('sessions.sqlite3*'):
                self.assertNotIn(CONFIG['DOCPILOT_API_KEY'].encode(),path.read_bytes())

    def test_query_containing_configured_credential_is_not_persisted(self):
        with tempfile.TemporaryDirectory() as folder:
            model=Mock()
            with self.assertRaises(DurableError):self.make(folder,model).start('question '+CONFIG['DOCPILOT_API_KEY'])
            model.assert_not_called()
            for path in Path(folder).glob('sessions.sqlite3*'):
                self.assertNotIn(CONFIG['DOCPILOT_API_KEY'].encode(),path.read_bytes())

    def test_real_verified_read_budget_survives_two_resumes(self):
        from docpilot.service import Assistant
        with tempfile.TemporaryDirectory() as folder:
            base=Assistant();initial=base.retrieve_evidence('padding','bm25')['results'][0]
            read=tool('read_section',{'source_id':initial['id'],'mode':'range','start':initial['start'],
                                      'end':min(initial['start']+4,initial['end'])})
            final_payload={'content':json.dumps({'claims':[{'text':'offline fixture','citations':[initial['id']]}],
                                               'limitations':[],'insufficient_evidence':False}),'tool_calls':[]}
            another_read=tool('read_section',{'source_id':initial['id'],'mode':'range','start':initial['start']+1,
                                             'end':min(initial['start']+4,initial['end'])})
            model=Mock(side_effect=[read,another_read,final_payload])
            def agent():return DurableAgent(base,model,CONFIG,Path(folder)/'sessions.sqlite3')
            first=agent().start('padding',pause_after_tool=True)
            self.assertEqual(first['agent']['counters']['reads'],1)
            second=agent().resume(first['run_id'])
            self.assertEqual(second['agent']['counters']['reads'],1)
            self.assertEqual(second['agent']['counters']['tool_rejections'],1)
            self.assertTrue(any(e.get('error')=='read_budget_exhausted' for e in second['agent']['events']))
            final=agent().resume(first['run_id'])
            self.assertEqual(final['model_calls'],3)
            self.assertEqual(final['agent']['counters']['reads'],1)


@unittest.skipUnless(available(), 'Optional requirements-agent.txt not installed')
class CrossProcessTests(unittest.TestCase):
    def test_real_process_restart_and_two_crash_windows(self):
        from docpilot.durable_demo import demo
        result=demo()
        self.assertEqual(result['actual_model_api_calls'],0)
        self.assertTrue(result['different_processes'])
        self.assertTrue(result['saved_response_reused_after_crash'])
        self.assertTrue(result['in_flight_request_not_retried'])
        self.assertEqual(result['paused']['searches'],result['resumed']['searches'])
