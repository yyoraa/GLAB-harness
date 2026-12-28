import copy, json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from glab.core import run, read, write, decide, validate, Model, fetch, public_url, decide_group

TEXT='Lake Example is a lake in Canada. A cyanobacterial bloom was observed on 2024-08-02. A drinking-water advisory began on 2024-08-03.'
def record():
    return {'lake':'Lake Example','country':'Canada','waterbody_type':'lake','kind':'bloom_event','description':'A cyanobacterial bloom was observed.', 'dates':[{'value':'2024-08-02','role':'occurrence','boundary':'point','quote':'A cyanobacterial bloom was observed on 2024-08-02.'},{'value':'2024-08-03','role':'advisory','boundary':'start','quote':'A drinking-water advisory began on 2024-08-03.'}], 'evidence':{'lake':'Lake Example','country':'Canada','waterbody_type':'Lake Example is a lake','kind':'A cyanobacterial bloom was observed','description':'A cyanobacterial bloom was observed'},'uncertainties':['Bloom end unknown']}
class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.base=Path(self.tmp.name)
        (self.base/'source.txt').write_text(TEXT); write(self.base/'manifest.json',{'sources':[{'id':'S1','path':'source.txt'}]})
        self.fixture={'extractor:S1':{'records':[record()]},'checker:S1:0':{'verdict':'pass','issues':[]},'auditor:S1':{'records':[record()]}}
        self.config={'provider':'replay','fixture':'fixture.json','max_calls':20,'max_tokens':200000,'audit_fraction':1}
    def execute(self,mode='rule_based'):
        write(self.base/'fixture.json',self.fixture); write(self.base/'config.json',self.config)
        return run(self.base/'manifest.json',self.base/'config.json',self.base/'out',mode)
    def test_end_to_end_human_gate(self):
        result=self.execute(); self.assertTrue(result['complete']); self.assertEqual(result['calls'],3)
        self.assertEqual(read(self.base/'out/verified_events.json'),[])
        c=read(self.base/'out/candidates.json')[0]
        decide(self.base/'out',c['id'],'approve','test reviewer','test-only confirmation',c['fingerprint'])
        self.assertEqual(len(read(self.base/'out/verified_events.json')),1)
        decide(self.base/'out',c['id'],'reject','test reviewer','retracted',c['fingerprint'])
        self.assertEqual(read(self.base/'out/verified_events.json'),[])
    def test_stale_review_rejected(self):
        self.execute(); c=read(self.base/'out/candidates.json')[0]
        with self.assertRaisesRegex(ValueError,'Stale'): decide(self.base/'out',c['id'],'approve','x','y','old')
    def test_hallucinated_quote_blocked_even_checker_pass(self):
        self.fixture['extractor:S1']['records'][0]['evidence']['lake']='nonexistent'
        self.config['max_reworks']=0; self.execute(); c=read(self.base/'out/candidates.json')[0]
        self.assertEqual(c['status'],'blocked')
        with self.assertRaisesRegex(ValueError,'Hard validation'): decide(self.base/'out',c['id'],'approve','x','y',c['fingerprint'])
    def test_rework_uses_feedback(self):
        self.fixture['checker:S1:0']={'verdict':'rework','issues':['Correct date role']}
        self.fixture['extractor:S1:rework:1']={'records':[record()]}
        self.fixture['checker:S1:1']={'verdict':'pass','issues':[]}
        self.assertEqual(self.execute()['calls'],5)
        req=read(self.base/'out/calls/0003-extractor.request.json'); self.assertIn('Correct date role',req['payload']['feedback'])
    def test_budget_failure_visible(self):
        self.config['max_calls']=0; result=self.execute(); self.assertFalse(result['complete']); self.assertEqual(result['candidate_count'],0)
        self.assertIn('budget',read(self.base/'out/errors.json')[0]['error'])
    def test_bad_calendar_date(self):
        r=record(); r['dates'][0]['value']='2024-02-30'; self.assertTrue(validate(r,{'text':TEXT}))
    def test_direct_no_checker(self):
        self.assertEqual(self.execute('direct')['calls'],1)
        self.assertEqual(read(self.base/'out/candidates.json')[0]['status'],'needs_review')
    def test_audit_finds_omitted_record(self):
        self.fixture['extractor:S1']={'records':[]}; self.execute()
        self.assertTrue(read(self.base/'out/audit.json')[0]['disagrees'])
        self.assertEqual(len(read(self.base/'out/audit.json')[0]['records']),1)
    def test_audit_is_blind_to_candidates(self):
        self.execute(); payload=read(self.base/'out/calls/0003-auditor.request.json')['payload']
        self.assertEqual(set(payload),{'source_id','source'})
    def test_no_overwrite_existing_run(self):
        self.execute()
        with self.assertRaisesRegex(ValueError,'fresh'): self.execute()
    def test_non_event_cannot_be_verified_event(self):
        r=record(); r['kind']='monitoring_observation'; self.fixture['extractor:S1']={'records':[r]}; self.execute()
        c=read(self.base/'out/candidates.json')[0]
        with self.assertRaisesRegex(ValueError,'Only bloom_event'): decide(self.base/'out',c['id'],'approve','x','y',c['fingerprint'])
    def test_report_escapes_html(self):
        self.fixture['extractor:S1']['records'][0]['lake']='<script>alert(1)</script>'; self.execute()
        text=(self.base/'out/review.html').read_text(); self.assertNotIn('<script>',text); self.assertIn('&lt;script&gt;',text)
    def test_configured_byte_limit_reaches_rule_fetch(self):
        self.config['max_source_bytes']=40
        result=self.execute()
        self.assertFalse(result['complete']); self.assertEqual(result['calls'],0)
        self.assertIn('byte limit',read(self.base/'out/errors.json')[0]['error'])
    def test_source_path_escape_rejected(self):
        with self.assertRaisesRegex(ValueError,'inside'): fetch({'id':'x','path':'../outside.txt'},self.base,self.base)
    def test_private_network_blocked(self):
        with patch('socket.getaddrinfo',return_value=[(2,1,6,'',('127.0.0.1',80))]):
            with self.assertRaisesRegex(ValueError,'Non-public'): public_url('http://example.org')
    def test_no_silent_truncation(self):
        self.config['max_source_chars']=30; self.assertFalse(self.execute()['complete'])
    def test_link_unknown_id_rejected(self):
        self.fixture['extractor:S1']['records'].append(record())
        self.fixture['linker:all']={'groups':[{'record_ids':['S1-001','invented'],'reason':'same'}]}
        self.execute(); self.assertEqual(read(self.base/'out/groups.json'),[]); self.assertTrue(read(self.base/'out/errors.json'))
    def test_link_preserves_originals(self):
        self.fixture['extractor:S1']['records'].append(record())
        self.fixture['linker:all']={'groups':[{'record_ids':['S1-001','S1-002'],'reason':'duplicate report'}]}
        self.fixture['link_checker:all']={'approved_groups':[0],'issues':[]}
        self.execute(); self.assertEqual(len(read(self.base/'out/candidates.json')),2)
        self.assertTrue(read(self.base/'out/groups.json')[0]['checker_approved'])
    def test_malformed_checker_is_failure(self):
        self.fixture['checker:S1:0']={'verdict':'pass'}; self.assertFalse(self.execute()['complete'])
    def test_group_review_merges_without_losing_records(self):
        self.fixture['extractor:S1']['records'].append(record())
        self.fixture['linker:all']={'groups':[{'record_ids':['S1-001','S1-002'],'reason':'same event'}]}
        self.fixture['link_checker:all']={'approved_groups':[0],'issues':[]}
        self.execute(); root=self.base/'out'; g=read(root/'groups.json')[0]
        with self.assertRaisesRegex(ValueError,'every member'): decide_group(root,g['id'],'approve','x','same event',g['fingerprint'])
        for c in read(root/'candidates.json'): decide(root,c['id'],'approve','x','confirmed',c['fingerprint'])
        self.assertEqual(read(root/'verified_events.json'),[])
        decide_group(root,g['id'],'approve','x','same event',g['fingerprint'])
        self.assertEqual(len(read(root/'verified_events.json')),1)
        self.assertEqual(len(read(root/'verified_events.json')[0]['records']),2)
        c=read(root/'candidates.json')[0]; decide(root,c['id'],'reject','x','withdraw',c['fingerprint'])
        self.assertEqual(read(root/'verified_events.json'),[])
    def test_audit_error_marks_run_incomplete(self):
        del self.fixture['auditor:S1']; result=self.execute(); self.assertFalse(result['complete'])
    def test_empty_check_issues_cannot_pass_bad_schema(self):
        self.fixture['extractor:S1']['records'][0]['dates']='2024'
        self.config['max_reworks']=0; self.execute()
        self.assertEqual(read(self.base/'out/candidates.json')[0]['status'],'blocked')
    def test_token_budget_prevents_calls(self):
        self.config['max_tokens']=1; result=self.execute(); self.assertEqual(result['calls'],0); self.assertFalse(result['complete'])
    def test_duplicate_source_ids_rejected(self):
        write(self.base/'manifest.json',{'sources':[{'id':'S1','path':'source.txt'},{'id':'S1','path':'source.txt'}]})
        with self.assertRaisesRegex(ValueError,'Duplicate'): self.execute()
    def test_model_transport_and_usage(self):
        from io import BytesIO
        root=self.base/'model'; root.mkdir()
        response=BytesIO(json.dumps({'choices':[{'message':{'content':'{"records":[]}'}}],'usage':{'total_tokens':15}}).encode())
        model=Model({'provider':'openai_compatible','base_url':'https://example.org/v1','model':'test'},root)
        with patch.dict('os.environ',{'GLAB_API_KEY':'test-only-value'}), patch('glab.core.urlopen',return_value=response) as request:
            self.assertEqual(model.call('extractor',{'source':'test'},'S1'),{'records':[]})
            self.assertEqual(request.call_args.args[0].full_url,'https://example.org/v1/chat/completions')
        self.assertIn('live_model',(root/'trace.jsonl').read_text())
        self.assertNotIn('test-only-value',''.join(p.read_text() for p in root.rglob('*.json')))
    def test_transport_failure_does_not_leak_error_body(self):
        root=self.base/'model'; root.mkdir(); model=Model({'base_url':'https://example.org/v1','model':'x'},root)
        with patch.dict('os.environ',{'GLAB_API_KEY':'test-only-value'}), patch('glab.core.urlopen',side_effect=Exception('private-provider-detail')):
            with self.assertRaisesRegex(RuntimeError,'Model transport failed'): model.call('extractor',{},'S1')
        self.assertNotIn('private-provider-detail',(root/'trace.jsonl').read_text())
if __name__=='__main__': unittest.main()
