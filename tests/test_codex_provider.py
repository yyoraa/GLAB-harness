import json,subprocess,unittest
from unittest.mock import patch
from glab.codex_provider import invoke
class CodexProviderTests(unittest.TestCase):
    def test_only_final_public_output_and_web_metadata_returned(self):
        events=[{'type':'item.completed','item':{'type':'reasoning','text':'PRIVATE TEST STRING'}},{'type':'item.completed','item':{'type':'agent_message','text':'{"ok":true}'}},{'type':'turn.completed','usage':{'input_tokens':3,'output_tokens':2}}]
        completed=subprocess.CompletedProcess([],0,'\n'.join(map(json.dumps,events)),'')
        with patch('subprocess.run',return_value=completed) as mock:
            answer,usage,transport=invoke({'model':'gpt-5.6-sol','reasoning_effort':'medium'},'prompt',{},'main')
            args=mock.call_args.args[0]
        self.assertEqual(answer,{'ok':True});self.assertNotIn('PRIVATE TEST STRING',json.dumps([answer,usage,transport]))
        self.assertIn('gpt-5.6-sol',args);self.assertIn('model_reasoning_effort="medium"',args);self.assertIn('web_search="disabled"',args)
    def test_unexpected_shell_event_fails_role(self):
        events=[{'type':'item.completed','item':{'type':'command_execution'}},{'type':'item.completed','item':{'type':'agent_message','text':'{"ok":true}'}}]
        completed=subprocess.CompletedProcess([],0,'\n'.join(map(json.dumps,events)),'')
        with patch('subprocess.run',return_value=completed):
            with self.assertRaisesRegex(RuntimeError,'disallowed'):invoke({'model':'gpt-5.6-sol'},'prompt',{},'main')

    def test_independent_coverage_audit_can_search(self):
        event={'type':'item.completed','item':{'type':'agent_message','text':'{"sources":[]}'}}
        completed=subprocess.CompletedProcess([],0,json.dumps(event),'')
        with patch('subprocess.run',return_value=completed) as mock:
            invoke({'model':'gpt-5.6-sol'},'prompt',{},'coverage_auditor')
        self.assertIn('web_search="live"',mock.call_args.args[0])
