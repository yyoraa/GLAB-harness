import unittest,tempfile
from pathlib import Path
from unittest.mock import patch
from glab.core import read,write
from glab.orchestrator import Coordinator
from test_pipeline import record,TEXT

class AutonomyTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.base=Path(self.tmp.name)
        write(self.base/'fixture.json',{})
        write(self.base/'manifest.json',{'sources':[],'leads':[{'url':'https://example.org/event','title':'Previously rejected lead'}]})
        write(self.base/'config.json',{'provider':'replay','fixture':'fixture.json','autonomous_remediation':True,'require_coverage_audit':True,'max_sources':2})
        self.c=Coordinator(self.base/'manifest.json',self.base/'config.json',self.base/'out')
    def do(self,a,**kw): self.c.dispatch({'action_id':a,'reason':'Observed gap requires remediation',**kw},self.c.available())
    def test_recovery_inspects_without_promoting(self):
        self.do('inspect_lead:L001');self.assertEqual(self.c.states['M001']['stage'],'pending')
        self.assertEqual(self.c.candidates(),[]);self.assertEqual(read(self.c.root/'verified_events.json'),[])
    def test_failed_search_history_is_recoverable(self):
        self.c.tasks['Q1']={'status':'failed','region':'Japan','history':[{'search_report':{'sources':[{'url':'https://example.org/older'}]}}]}
        self.c.available();self.assertEqual(self.c.leads['L002']['url'],'https://example.org/older')
        self.assertIn('inspect_lead:L002',[a['action_id'] for a in self.c.available()])
    def test_independent_audit_never_sees_primary_leads(self):
        with patch.object(self.c.model,'call',return_value={'queries':['lake bloom'],'sources':[],'gaps':['No result']}) as call:
            self.do('coverage_audit')
        payload=call.call_args.args[1]
        self.assertNotIn('example.org',str(payload));self.assertNotIn('search_reports',payload)
        self.assertEqual(self.c.coverage_audits[0]['status'],'unverified_leads')
    def test_audit_cannot_exceed_query_budget(self):
        with patch.object(self.c.model,'call',return_value={'queries':['a','b','c'],'sources':[],'gaps':[]}): self.do('coverage_audit')
        self.assertTrue(any('budget' in e['error'] for e in self.c.errors))
        self.assertEqual(self.c.coverage_audits[0]['status'],'attempted')
    def test_strategy_is_run_only_and_cannot_set_permissions(self):
        self.do('adapt_strategy',strategy={'role':'extractor','guidance':'Separate publication from occurrence dates.','evidence':'Checker found publication-date conflation.'})
        self.assertEqual(self.c.guidance('extractor')[0]['scope'],'run_only_advice')
        self.assertEqual(self.c.guidance('checker'),[])
        with self.assertRaises(ValueError): self.do('adapt_strategy',strategy={'role':'extractor','guidance':'x','evidence':'x','human_verified':True})
        self.assertEqual(read(self.c.root/'verified_events.json'),[])
    def prepare_origin(self):
        self.do('inspect_lead:L001');s=self.c.states['M001'];s.update(stage='resolved',records=[record()],check={'verdict':'pass','issues':[]})
        self.c.sources['M001']={'id':'M001','url':'https://example.org/event','text':TEXT,'text_sha256':'eventhash'}
        with patch.object(self.c.model,'call',return_value={'queries':['origin'],'sources':[{'url':'https://example.org/origin','title':'Origin'}],'gaps':[]}): self.do('find_origin:M001_0')
    def test_origin_requires_quotes_in_both_fetched_sources(self):
        self.prepare_origin()
        source={'text':'This is a natural lake. Lake origin information.','text_sha256':'originhash','fetched_at':'now'}
        check={'verdict':'pass','issues':[],'quote':'This is a natural lake.','identity_quote':'Lake origin information.','event_identity_quote':'fabricated'}
        with patch('glab.autonomy.fetch',return_value=source),patch.object(self.c.model,'call',return_value=check):self.do('verify_origin:M001_0')
        self.assertEqual(self.c.origin_registry,[]);self.assertTrue(self.c.errors)
    def test_origin_support_remains_candidate_and_source_bound(self):
        self.prepare_origin()
        source={'text':'This is a natural lake. Lake origin information.','text_sha256':'originhash','fetched_at':'now'}
        check={'verdict':'pass','issues':[],'quote':'This is a natural lake.','identity_quote':'Lake origin information.','event_identity_quote':TEXT[:20]}
        with patch('glab.autonomy.fetch',return_value=source),patch.object(self.c.model,'call',return_value=check):self.do('verify_origin:M001_0')
        self.assertEqual(self.c.origin_registry[0]['event_source_ids'],['M001'])
        self.assertFalse(self.c.origin_registry[0]['human_verified']);self.assertEqual(read(self.c.root/'verified_events.json'),[])
    def test_required_audit_cannot_be_skipped(self):
        self.assertNotIn('finish',[a['action_id'] for a in self.c.available()])
    def test_no_arbitrary_tool_action(self):
        with self.assertRaises(ValueError):self.do('execute_shell')
    def test_audit_disagreement_returns_to_main_for_repair(self):
        self.do('inspect_lead:L001');s=self.c.states['M001'];s.update(stage='resolved',records=[record()],version=1,check={'verdict':'pass','issues':[]})
        self.c.sources['M001']={'id':'M001','text':TEXT,'text_sha256':'x'}
        with patch.object(self.c.model,'call',return_value={'records':[]}):self.do('audit:M001')
        self.assertEqual(s['stage'],'needs_decision')
        self.assertIn('rework:M001',[a['action_id'] for a in self.c.available()])
        with patch.object(self.c.model,'call',return_value={'records':[record()]}) as call:self.do('rework:M001')
        self.assertIn('Independent audit disagrees',call.call_args.args[1]['feedback'][0])
    def test_independent_audit_omits_task_failure_context(self):
        self.c.objective='Lake Biwa prior failure: do not treat 1984 as a bloom.'
        with patch.object(self.c.model,'call',return_value={'queries':[],'sources':[],'gaps':[]}) as call:self.do('coverage_audit')
        self.assertNotIn('Biwa',str(call.call_args.args[1]));self.assertNotIn('1984',str(call.call_args.args[1]))
    def test_failed_origin_can_be_retried_by_main(self):
        self.prepare_origin()
        with patch('glab.autonomy.fetch',side_effect=ValueError('Access failed')):self.do('verify_origin:M001_0')
        self.assertIn('revise_origin:M001_0',[a['action_id'] for a in self.c.available()])
        with patch.object(self.c.model,'call',return_value={'queries':['alternative'],'sources':[],'gaps':['No alternative']}) as call:self.do('revise_origin:M001_0')
        self.assertEqual(self.c.origin_jobs['M001_0']['revision'],1)
        self.assertTrue(call.call_args.args[1]['failure_feedback'])
        self.assertNotIn('revise_origin:M001_0',[a['action_id'] for a in self.c.available()])
