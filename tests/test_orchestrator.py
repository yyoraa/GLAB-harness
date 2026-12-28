import unittest, tempfile
from pathlib import Path
from unittest.mock import patch
from glab.core import write,read,run
from glab.orchestrator import Coordinator
from test_pipeline import record,TEXT

class MainTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.base=Path(self.tmp.name)
        (self.base/'source.txt').write_text(TEXT)
        write(self.base/'manifest.json',{'sources':[{'id':'S1','path':'source.txt'}]})
        self.f={'extractor:S1':{'records':[record()]},'checker:S1:0':{'verdict':'pass','issues':[]},'auditor:S1':{'records':[record()]}}
        self.config={'provider':'replay','fixture':'fixture.json','max_calls':30,'max_tokens':200000,'max_steps':30,'audit_fraction':1}
    def execute(self,seq):
        for i,a in enumerate(seq,1): self.f['main:'+str(i)]={'action_id':a,'reason':'Test decision'}
        write(self.base/'fixture.json',self.f);write(self.base/'config.json',self.config)
        return run(self.base/'manifest.json',self.base/'config.json',self.base/'out')
    def test_source_budget_blocks_search_but_preserves_processing(self):
        self.config['max_sources']=1
        write(self.base/'fixture.json',self.f);write(self.base/'config.json',self.config)
        c=Coordinator(self.base/'manifest.json',self.base/'config.json',self.base/'out')
        c.allowed_regions=['Asia','Europe']
        c.tasks['Q001']={'status':'pending','region':'Asia'}
        ids={a['action_id'] for a in c.available()}
        self.assertNotIn('create_task',ids);self.assertNotIn('retrieve:Q001',ids)
        self.assertIn('fetch:S1',ids)
        for action in ['fetch:S1','extract:S1','check:S1','audit:S1','finish']:
            c.dispatch({'action_id':action,'reason':'Regression test'},c.available())
        c.persist()
        self.assertFalse(read(self.base/'out/run.json')['complete'])
        self.assertEqual(c.tasks['Q001']['status'],'budget_blocked')
        self.assertEqual(len([e for e in c.errors if e['stage']=='source_budget']),1)
        self.assertEqual(read(self.base/'out/verified_events.json'),[])

    def test_failed_source_stays_charged(self):
        self.config['max_sources']=1
        write(self.base/'fixture.json',self.f);write(self.base/'config.json',self.config)
        c=Coordinator(self.base/'manifest.json',self.base/'config.json',self.base/'out')
        c.allowed_regions=['Asia'];c.states['S1']['failed']=True
        c.tasks['Q001']={'status':'pending','region':'Asia'}
        actions=c.available()
        self.assertIn('finish',{a['action_id'] for a in actions})
        self.assertNotIn('retrieve:Q001',{a['action_id'] for a in actions})
        budget=c.full_state_payload(actions)['budget']
        self.assertEqual((budget['source_attempts_used'],budget['sources_fetched'],budget['source_slots_remaining']),(1,0,0))

    def test_configured_byte_limit_reaches_main_fetch(self):
        self.config['max_source_bytes']=40
        result=self.execute(['fetch:S1','finish'])
        self.assertFalse(result['complete']); self.assertEqual(result['source_count'],0)
        self.assertIn('byte limit',read(self.base/'out/errors.json')[0]['error'])
    def test_real_dispatch_not_decorative_plan(self):
        result=self.execute(['fetch:S1','extract:S1','check:S1','audit:S1','finish'])
        self.assertTrue(result['complete']);self.assertEqual(result['calls'],8)
        self.assertEqual(len(read(self.base/'out/main_decisions.json')),5)
        self.assertEqual(read(self.base/'out/verified_events.json'),[])
    def test_main_cannot_skip_check(self):
        r=self.execute(['fetch:S1','extract:S1','finish']);self.assertFalse(r['complete'])
    def test_main_cannot_skip_required_audit(self):
        r=self.execute(['fetch:S1','extract:S1','check:S1','finish']);self.assertFalse(r['complete'])
    def test_main_cannot_approve_human_truth(self):
        r=self.execute(['approve:S1']);self.assertFalse(r['complete']);self.assertEqual(read(self.base/'out/verified_events.json'),[])
    def test_main_selects_rework(self):
        self.f['checker:S1:0']={'verdict':'rework','issues':['Check date role']}
        self.f['auditor:S1:version:2']={'records':[record()]}
        self.f['extractor:S1:rework:1']={'records':[record()]};self.f['checker:S1:1']={'verdict':'pass','issues':[]}
        r=self.execute(['fetch:S1','extract:S1','check:S1','rework:S1','check:S1','audit:S1','finish'])
        self.assertTrue(r['complete']);self.assertEqual(read(self.base/'out/state.json')['S1']['reworks'],1)
    def test_main_can_escalate_instead_of_rework(self):
        self.f['checker:S1:0']={'verdict':'human','issues':['Ambiguous']}
        r=self.execute(['fetch:S1','extract:S1','check:S1','escalate:S1','audit:S1','finish'])
        self.assertTrue(r['complete']);self.assertEqual(read(self.base/'out/candidates.json')[0]['status'],'needs_review')
    def test_step_budget(self):
        self.config['max_steps']=1;r=self.execute(['fetch:S1']);self.assertFalse(r['complete'])
    def test_no_rule_fallback_if_main_invalid(self):
        r=self.execute(['invented_action']);self.assertEqual(r['source_count'],0)
    def test_dynamic_task_definition(self):
        write(self.base/'manifest.json',{'sources':[],'regions':['Brazil'],'objective':'Find lake blooms in 2023'})
        write(self.base/'fixture.json',{});write(self.base/'config.json',self.config)
        c=Coordinator(self.base/'manifest.json',self.base/'config.json',self.base/'out')
        choice={'action_id':'create_task','reason':'Missing Brazilian coverage','task':{'region':'Brazil','language':'pt','source_type':'government','objective':'Lake blooms Brazil 2023','query_budget':2}}
        c.dispatch(choice,c.available());self.assertEqual(c.tasks['Q001']['language'],'pt')
        self.assertIn('retrieve:Q001',[a['action_id'] for a in c.available()])
    def test_task_scope_guard(self):
        write(self.base/'manifest.json',{'sources':[],'regions':['Brazil']});write(self.base/'fixture.json',{});write(self.base/'config.json',self.config)
        c=Coordinator(self.base/'manifest.json',self.base/'config.json',self.base/'out')
        with self.assertRaisesRegex(ValueError,'outside'): c.dispatch({'action_id':'create_task','reason':'test','task':{'region':'elsewhere'}},c.available())
    def test_handoff_is_to_retrieval_agent_then_checker(self):
        write(self.base/'manifest.json',{'sources':[],'regions':['Brazil']});write(self.base/'fixture.json',{'retrieval:Q001':{'queries':['lake'],'sources':[],'gaps':['No result']},'checker:retrieval:Q001':{'verdict':'pass','issues':[]}});write(self.base/'config.json',self.config)
        c=Coordinator(self.base/'manifest.json',self.base/'config.json',self.base/'out')
        c.dispatch({'action_id':'create_task','reason':'test','task':{'region':'Brazil','language':'pt','source_type':'news','objective':'lake blooms','query_budget':1}},c.available())
        c.dispatch({'action_id':'retrieve:Q001','reason':'test'},c.available());self.assertEqual(c.tasks['Q001']['status'],'searched')
        self.assertNotIn('finish',[a['action_id'] for a in c.available()])
        c.dispatch({'action_id':'check_retrieval:Q001','reason':'test'},c.available());self.assertEqual(c.tasks['Q001']['status'],'checked')
    def test_gap_revision_preserves_search_history(self):
        write(self.base/'manifest.json',{'sources':[],'regions':['Brazil']});write(self.base/'fixture.json',{'retrieval:Q001':{'queries':['lake'],'sources':[],'gaps':['No result']},'checker:retrieval:Q001':{'verdict':'rework','issues':['Try news']}});write(self.base/'config.json',self.config)
        c=Coordinator(self.base/'manifest.json',self.base/'config.json',self.base/'out')
        task={'region':'Brazil','language':'pt','source_type':'government','objective':'lake blooms 2023','query_budget':1}
        c.dispatch({'action_id':'create_task','reason':'test','task':task},c.available())
        c.dispatch({'action_id':'retrieve:Q001','reason':'test'},c.available());c.dispatch({'action_id':'check_retrieval:Q001','reason':'test'},c.available())
        self.assertIn('revise_task:Q001',[a['action_id'] for a in c.available()])
        c.dispatch({'action_id':'revise_task:Q001','reason':'Switch to news','task':{**task,'source_type':'news'}},c.available())
        self.assertEqual(c.tasks['Q001']['revision'],1)
        self.assertEqual(c.tasks['Q001']['history'][0]['search_report']['gaps'],['No result'])
    def test_invalid_main_task_can_be_corrected(self):
        write(self.base/'manifest.json',{'sources':[],'regions':['Brazil']})
        task={'region':'Brazil','language':'pt','source_type':'government','objective':'lake blooms 2023','query_budget':1}
        self.f.update({'main:1':{'action_id':'create_task','reason':'test','task':{**task,'source_type':'government/news'}},'main:2':{'action_id':'create_task','reason':'Correct enum','task':task},'main:3':{'action_id':'retrieve:Q001','reason':'test'},'retrieval:Q001':{'queries':['lake'],'sources':[],'gaps':['No result']},'main:4':{'action_id':'check_retrieval:Q001','reason':'test'},'checker:retrieval:Q001':{'verdict':'pass','issues':[]},'main:5':{'action_id':'finish','reason':'Budgeted pilot complete with explicit no results'}})
        write(self.base/'fixture.json',self.f);write(self.base/'config.json',self.config)
        r=run(self.base/'manifest.json',self.base/'config.json',self.base/'out')
        self.assertTrue(r['complete']);self.assertEqual(len(read(self.base/'out/main_rejections.json')),1)
