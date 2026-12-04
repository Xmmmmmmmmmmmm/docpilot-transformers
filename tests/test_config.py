import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from docpilot.service import settings, configuration_status


class ConfigTests(unittest.TestCase):
    def config_with(self, text, env):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / '.env').write_text(text, encoding='utf-8')
            with patch('docpilot.service.ROOT', root), patch.dict('os.environ', env, clear=True):
                return settings(), configuration_status()

    def test_reuses_dashscope_without_exposing_secret(self):
        config, status = self.config_with('DOCPILOT_MODEL=qwen-max\nDOCPILOT_BASE_URL=https://example.org/v1\n',
                                          {'DASHSCOPE_API_KEY': 'fake-secret'})
        self.assertEqual(config['DOCPILOT_API_KEY'], 'fake-secret')
        self.assertTrue(status['ready'])
        self.assertNotIn('fake-secret', str(status))

    def test_explicit_project_key_wins(self):
        config, _ = self.config_with('DOCPILOT_API_KEY=project-key', {'DASHSCOPE_API_KEY': 'provider-key'})
        self.assertEqual(config['DOCPILOT_API_KEY'], 'project-key')

    def test_empty_process_value_does_not_mask_dotenv(self):
        config, _ = self.config_with('DOCPILOT_MODEL=qwen-max', {'DOCPILOT_MODEL': ''})
        self.assertEqual(config['DOCPILOT_MODEL'], 'qwen-max')

    def test_unrelated_openai_key_never_used(self):
        config, status = self.config_with('', {'OPENAI_API_KEY': 'unrelated-secret'})
        self.assertEqual(config['DOCPILOT_API_KEY'], '')
        self.assertFalse(status['ready'])

    def test_project_proxy_mode_is_explicit_and_validated(self):
        text = 'DOCPILOT_MODEL=test\nDOCPILOT_BASE_URL=https://example.org/v1\nDOCPILOT_PROXY_MODE=direct\n'
        config, status = self.config_with(text, {'DASHSCOPE_API_KEY': 'fake-secret'})
        self.assertEqual(config['DOCPILOT_PROXY_MODE'], 'direct')
        self.assertTrue(status['ready'])
        _, status = self.config_with(text, {'DASHSCOPE_API_KEY': 'fake-secret', 'DOCPILOT_PROXY_MODE': 'typo'})
        self.assertFalse(status['ready'])
