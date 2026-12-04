import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock,patch
from docpilot.agent import Agent,probe_tools
from docpilot.corpus import VERSION

CONFIG={'DOCPILOT_API_KEY':'fake-secret','DOCPILOT_BASE_URL':'https://example.org/v1','DOCPILOT_MODEL':'test'}
SOURCE={'id':'source','path':'docs/a.md','start':1,'end':3,'title':'A','heading':'A','text':'evidence','version':VERSION,'revision':'a'*40}


def answer(citations=None,insufficient=False):
    value={'claims':[] if insufficient else [{'text':'answer','citations':citations or ['source']}],
           'limitations':['missing information'] if insufficient else [],'insufficient_evidence':insufficient}
    return {'content':json.dumps(value),'tool_calls':[],'usage':{'total_tokens':10}}


def tool(name,args,count=1):
    calls=[{'id':f'call{i}','type':'function','function':{'name':name,'arguments':json.dumps(args)}} for i in range(count)]
    return {'content':'','tool_calls':calls,'message':{'role':'assistant','content':None,'tool_calls':calls},'usage':{'total_tokens':5}}


class FakeAssistant:
    def retrieve_evidence(self,q,backend):return {'results':[SOURCE]}


class AgentTests(unittest.TestCase):
    def run_agent(self,responses,**kwargs):
        with tempfile.TemporaryDirectory() as folder,patch('docpilot.agent.ROOT',Path(folder)),patch('docpilot.agent.settings',return_value=CONFIG):
            (Path(folder)/'data').mkdir();(Path(folder)/'data/index.json').write_text('[]')
            completion=Mock(side_effect=responses)
            result=Agent(FakeAssistant(),completion).ask('question',**kwargs)
            saved=json.loads((Path(folder)/'runs'/(result['run_id']+'.json')).read_text(encoding='utf-8'))
            self.assertEqual(saved['agent']['termination_reason'],result['agent']['termination_reason'])
            self.assertNotIn('fake-secret',json.dumps(saved))
            return result,completion

    def test_direct_answer_is_model_choice_and_one_request(self):
        r,model=self.run_agent([answer()])
        self.assertEqual(r['status'],'generated');self.assertEqual(r['model_calls'],1)
        self.assertEqual(r['agent']['counters']['searches'],1)

    def test_search_observation_then_final_answer(self):
        r,model=self.run_agent([tool('search_docs',{'query':'specific term'}),answer()])
        self.assertEqual(r['model_calls'],2);self.assertEqual(r['agent']['counters']['searches'],2)
        self.assertTrue(any(m['role']=='tool' for m in model.call_args_list[-1].args[1]))
        self.assertEqual(r['usage']['total_tokens'],15)

    def test_unknown_tool_is_rejected_and_then_forced_to_finish(self):
        r,model=self.run_agent([tool('run_shell',{'command':'anything'}),answer(insufficient=True)])
        self.assertEqual(r['agent']['counters']['tool_rejections'],1)
        self.assertEqual(model.call_args_list[-1].kwargs['tool_choice'],'none')
        self.assertEqual(r['status'],'insufficient_evidence')

    def test_repeat_of_initial_search_is_rejected_without_second_search(self):
        r,_=self.run_agent([tool('search_docs',{'query':' question '}),answer(insufficient=True)])
        self.assertEqual(r['agent']['counters']['searches'],1)
        self.assertTrue(any(e.get('error')=='duplicate_action' for e in r['agent']['events']))

    def test_parallel_calls_and_calls_when_disabled_never_execute(self):
        for response,limit in [(tool('search_docs',{'query':'q'},2),3),(tool('search_docs',{'query':'q'}),1)]:
            with self.subTest(limit=limit):
                r,model=self.run_agent([response],max_model_calls=limit)
                self.assertEqual(r['agent']['termination_reason'],'invalid_tool_batch')
                self.assertEqual(r['agent']['counters']['searches'],1)
                self.assertEqual(model.call_count,1)

    def test_budget_exhaustion_and_rejected_extra_search_terminate(self):
        r,model=self.run_agent([tool('search_docs',{'query':'q1'}),tool('search_docs',{'query':'q2'}),answer(insufficient=True)])
        self.assertEqual(model.call_count,3);self.assertEqual(r['agent']['counters']['searches'],2)
        self.assertEqual(model.call_args_list[-1].kwargs['tool_choice'],'none')

    def test_invalid_final_citation_fails_without_model_retry(self):
        r,model=self.run_agent([answer(['invented'])])
        self.assertEqual(r['status'],'agent_failed');self.assertIsNone(r['answer'])
        self.assertEqual(model.call_count,1)

    def test_elapsed_deadline_before_decision_makes_no_model_request(self):
        class Clock:
            value=0
            def __call__(self):return self.value
        clock=Clock()
        class SlowRetrieval:
            def retrieve_evidence(self,q,backend):clock.value=121;return {'results':[SOURCE]}
        with tempfile.TemporaryDirectory() as folder,patch('docpilot.agent.ROOT',Path(folder)),patch('docpilot.agent.settings',return_value=CONFIG):
            (Path(folder)/'data').mkdir();(Path(folder)/'data/index.json').write_text('[]')
            model=Mock();r=Agent(SlowRetrieval(),model,clock).ask('q')
            model.assert_not_called();self.assertEqual(r['agent']['termination_reason'],'deadline_exceeded')

    def test_probe_dry_run_does_not_call_model(self):
        with patch('docpilot.agent.chat') as model:
            self.assertEqual(probe_tools()['api_calls'],0);model.assert_not_called()
