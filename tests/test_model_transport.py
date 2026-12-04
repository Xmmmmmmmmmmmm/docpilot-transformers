import io
import json
import ssl
import tempfile
import unittest
from http.client import IncompleteRead, RemoteDisconnected
from pathlib import Path
from urllib.error import URLError
from unittest.mock import Mock, patch
from docpilot.llm import chat, ModelError
from docpilot.service import Assistant
from docpilot.retrieval import Searcher
from docpilot.diagnostics import record_error

CONFIG = {'DOCPILOT_API_KEY': 'fake-secret', 'DOCPILOT_MODEL': 'test',
          'DOCPILOT_BASE_URL': 'https://example.org/v1'}
RESPONSE = json.dumps({'choices': [{'message': {'content': 'OK'}}]}).encode()


class TransportTests(unittest.TestCase):
    def test_native_tool_only_message_is_normalized_without_reasoning(self):
        payload={'choices':[{'message':{'content':None,'reasoning_content':'not persisted',
          'tool_calls':[{'id':'call1','type':'function','function':{'name':'search_docs','arguments':'{"query":"q"}'}}]}}]}
        with patch('docpilot.llm.urlopen',return_value=io.BytesIO(json.dumps(payload).encode())) as send:
            result=chat(CONFIG,[],10,tools=[{'type':'function'}])
            self.assertEqual(result['tool_calls'][0]['function']['name'],'search_docs')
            self.assertNotIn('reasoning_content',result['message'])
            self.assertFalse(json.loads(send.call_args.args[0].data)['parallel_tool_calls'])

    def test_malformed_native_message_is_a_model_error(self):
        for message in ([],{'content':None,'tool_calls':[{'function':'invalid'}]}):
            payload={'choices':[{'message':message}]}
            with patch('docpilot.llm.urlopen',return_value=io.BytesIO(json.dumps(payload).encode())):
                with self.assertRaises(ModelError):chat(CONFIG,[],10,tools=[])

    def test_network_failures_are_classified_without_leaking_exception_text(self):
        cases = [(TimeoutError('fake-secret'), 'timeout'),
                 (URLError(TimeoutError('fake-secret')), 'timeout'),
                 (ConnectionResetError(10054, 'fake-secret'), 'connection_error'),
                 (RemoteDisconnected('fake-secret'), 'connection_error'),
                 (IncompleteRead(b'fake-secret'), 'connection_error'),
                 (URLError(ssl.SSLError('fake-secret')), 'tls_error')]
        for error, code in cases:
            with self.subTest(error=type(error).__name__), patch('docpilot.llm.urlopen', side_effect=error) as send:
                with self.assertRaises(ModelError) as caught:
                    chat(CONFIG, [], 10)
                self.assertEqual(caught.exception.code, code)
                self.assertNotIn('fake-secret', str(caught.exception) + json.dumps(caught.exception.public()))
                self.assertEqual(send.call_count, 1)

    def test_direct_mode_uses_per_request_opener_without_changing_global_proxy(self):
        opener = Mock()
        opener.open.return_value = io.BytesIO(RESPONSE)
        with patch('docpilot.llm.build_opener', return_value=opener) as build, patch('docpilot.llm.urlopen') as system:
            self.assertEqual(chat({**CONFIG, 'DOCPILOT_PROXY_MODE': 'direct'}, [], 10)['content'], 'OK')
            self.assertEqual(build.call_args.args[0].proxies, {})
            system.assert_not_called()
            opener.open.assert_called_once()

    def test_invalid_mode_never_sends_a_request(self):
        with patch('docpilot.llm.urlopen') as send:
            with self.assertRaises(ModelError):
                chat({**CONFIG, 'DOCPILOT_PROXY_MODE': 'typo'}, [], 10)
            send.assert_not_called()

    def test_generation_network_failure_returns_sources_and_saved_run(self):
        chunk = {'id': 'source', 'title': 'padding', 'heading': '', 'text': 'padding', 'version': 'v4.57.1'}
        with tempfile.TemporaryDirectory() as folder, patch('docpilot.service.ROOT', Path(folder)), \
             patch('docpilot.service.settings', return_value=CONFIG), \
             patch('docpilot.service.Searcher', return_value=Searcher([chunk])), \
             patch('docpilot.llm.urlopen', side_effect=ConnectionResetError(10054, 'fake-secret')):
            result = Assistant().ask('padding', generate=True)
            self.assertEqual(result['status'], 'generation_failed')
            self.assertEqual(result['model_error']['code'], 'connection_error')
            self.assertEqual(result['results'][0]['id'], 'source')
            self.assertEqual(result['model_calls'], 1)
            self.assertTrue((Path(folder)/'runs'/(result['run_id']+'.json')).exists())
            self.assertNotIn('fake-secret', json.dumps(result))

    def test_unexpected_error_log_does_not_include_exception_text_or_locals(self):
        with tempfile.TemporaryDirectory() as folder, patch('docpilot.diagnostics.ROOT', Path(folder)):
            try:
                raise RuntimeError('fake-secret')
            except RuntimeError as error:
                error_id = record_error(error)
            content = (Path(folder)/'runs/errors'/(error_id+'.json')).read_text()
            self.assertNotIn('fake-secret', content)
            data = json.loads(content)
            self.assertEqual(data['exception_type'], 'RuntimeError')
            self.assertTrue(data['frames'])

    def test_quality_baseline_non_thinking_is_explicit_and_old_default_unchanged(self):
        chunk={'id':'source','title':'padding','heading':'','text':'padding','version':'v4.57.1'}
        config={**CONFIG,'DOCPILOT_BASE_URL':'https://dashscope.aliyuncs.com/compatible-mode/v1'}
        payload={'choices':[{'message':{'content':json.dumps({'claims':[{'text':'answer','citations':['source']}],
                  'limitations':[],'insufficient_evidence':False})}}]}
        for enabled in (False,True):
            with self.subTest(enabled=enabled),tempfile.TemporaryDirectory() as folder, \
                 patch('docpilot.service.ROOT',Path(folder)),patch('docpilot.service.settings',return_value=config), \
                 patch('docpilot.service.Searcher',return_value=Searcher([chunk])), \
                 patch('docpilot.llm.urlopen',return_value=io.BytesIO(json.dumps(payload).encode())) as send:
                Assistant().ask('padding',generate=True,non_thinking=enabled)
                body=json.loads(send.call_args.args[0].data)
                self.assertEqual(body.get('enable_thinking'),False if enabled else None)
                self.assertEqual(body['max_tokens'],1800)
