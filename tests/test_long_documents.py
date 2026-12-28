import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from glab.long_documents import split_document
from glab.orchestrator import Coordinator
from glab.core import write, read
from glab.collection_export import classify
from test_pipeline import TEXT, record


class DocumentTests(unittest.TestCase):
    def test_lossless_unicode_windows_and_pages(self):
        text='湖'*12+'\f'+'水'*23+'\f'+'尾'*13
        chunks=split_document(text,20,8,4)
        recovered=text[:chunks[0]['end']]
        for left,right in zip(chunks,chunks[1:]):
            self.assertEqual(left['end']-right['start'],4)
            recovered+=text[left['end']:right['end']]
        self.assertEqual(recovered,text)
        self.assertEqual(chunks[-1]['page_end'],3)
        self.assertTrue(all(c['end']-c['start']<=20 for c in chunks))

    def test_limits_fail_without_silent_truncation(self):
        for args in [(20,1,4),(20,3,20),(0,4,0),(20,33,4)]:
            with self.assertRaises(ValueError): split_document('a'*80,*args)

    def coordinator(self, calls=50):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);base=Path(tmp.name)
        (base/'source.txt').write_text(TEXT+' '*len(TEXT)+TEXT)
        write(base/'manifest.json',{'sources':[{'id':'S1','path':'source.txt'}]})
        write(base/'fixture.json',{})
        write(base/'config.json',{'provider':'replay','fixture':'fixture.json','max_calls':calls,
                                 'max_source_chars':len(TEXT),'max_source_chunks':4,
                                 'source_chunk_overlap':0,'audit_fraction':1})
        c=Coordinator(base/'manifest.json',base/'config.json',base/'out')
        self.dispatch(c,'fetch:S1');return c

    def dispatch(self,c,action):
        c.dispatch({'action_id':action,'reason':'Document boundary regression'},c.available())

    def answers(self,role,payload,key):
        if role=='checker':return {'verdict':'pass','issues':[]}
        return {'records':[record()] if key.endswith((':chunk:1',':chunk:3')) else []}

    def test_complete_windows_still_require_context_review(self):
        c=self.coordinator();c.model.call=Mock(side_effect=self.answers)
        for action in ['extract:S1','check:S1','audit:S1']: self.dispatch(c,action)
        c.persist()
        self.assertNotIn('finish',[a['action_id'] for a in c.available()])
        self.assertIn('review_context:S1',[a['action_id'] for a in c.available()])
        candidate=c.candidates()[0]
        self.assertEqual(len(c.candidates()),1) # exact duplicate in overlapping/repeated text
        self.assertEqual(candidate['evidence_chunks'],[1,3])
        self.assertEqual(candidate['status'],'needs_review')
        self.assertEqual(classify(candidate)[0],'leads')
        self.assertFalse(c.meta['complete'])
        coverage=read(c.root/'document_coverage/S1.json')
        self.assertTrue(all(p['complete'] for p in coverage['stages'].values()))
        for call in c.model.call.call_args_list:
            role,payload,key=call.args
            self.assertLessEqual(len(payload['source']),len(TEXT))
            if role=='auditor': self.assertNotIn('records',payload)
        self.assertEqual(len(c.states),1)
        self.assertEqual(read(c.root/'verified_events.json'),[])

    def test_budget_stops_mid_document_without_completion(self):
        c=self.coordinator(calls=1)
        c.model.replay={'extractor:S1:chunk:1':{'records':[record()]}}
        self.dispatch(c,'extract:S1');c.persist()
        p=read(c.root/'document_coverage/S1.json')['stages']['S1:extractor']
        self.assertEqual(p['completed'],[1]);self.assertFalse(p['complete'])
        self.assertTrue(c.states['S1']['failed']);self.assertEqual(c.candidates(),[])
        self.assertFalse(c.meta['complete'])

    def test_evidence_must_be_in_current_window(self):
        c=self.coordinator();c.model.call=Mock(return_value={'records':[record()]})
        self.dispatch(c,'extract:S1') # second window contains only spaces
        self.assertTrue(c.states['S1']['failed'])
        self.assertIn('unsupported evidence',c.errors[-1]['error'])
        self.assertEqual(c.candidates(),[])

    def test_checker_disagreement_and_rework_remain_window_local(self):
        c=self.coordinator();c.model.call=Mock(side_effect=self.answers)
        self.dispatch(c,'extract:S1')
        c.model.call=Mock(return_value={'verdict':'rework','issues':['Inspect date context']})
        self.dispatch(c,'check:S1')
        self.assertEqual(c.states['S1']['stage'],'needs_decision')
        c.model.call=Mock(side_effect=self.answers);self.dispatch(c,'rework:S1')
        calls=c.model.call.call_args_list
        self.assertEqual(calls[1].args[1]['previous_records'],[])
        self.assertEqual(len(calls[0].args[1]['previous_records']),1)
        self.assertEqual(c.states['S1']['version'],2)

    def test_audit_omission_does_not_pass(self):
        c=self.coordinator();c.model.call=Mock(side_effect=self.answers)
        self.dispatch(c,'extract:S1');self.dispatch(c,'check:S1')
        c.model.call=Mock(return_value={'records':[]});self.dispatch(c,'audit:S1')
        self.assertTrue(c.audit[-1]['disagrees'])
        self.assertEqual(c.states['S1']['stage'],'needs_decision')

    def context_answers(self,role,payload,key):
        if payload.get('stage')=='cross_chunk_scan':
            if payload['source'].strip():
                return {'relation':'support','quotes':[TEXT],'issues':[]}
            return {'relation':'unrelated','quotes':[],'issues':[]}
        if payload.get('stage')=='cross_chunk_summary':
            return {'verdict':'pass','issues':[]}
        return self.answers(role,payload,key)

    def ready_for_context(self):
        c=self.coordinator();c.model.call=Mock(side_effect=self.context_answers)
        for action in ['extract:S1','check:S1','audit:S1']: self.dispatch(c,action)
        return c

    def test_context_review_requires_blind_audit_even_outside_sample(self):
        c=self.coordinator();c.states['S1']['audit_required_sample']=False
        c.model.call=Mock(side_effect=self.context_answers)
        for action in ['extract:S1','check:S1']:self.dispatch(c,action)
        self.assertTrue(c.required_audit(c.states['S1']))
        self.assertNotIn('review_context:S1',[a['action_id'] for a in c.available()])
        self.assertNotIn('finish',[a['action_id'] for a in c.available()])

    def test_successful_context_review_is_model_candidate_not_human_verified(self):
        c=self.ready_for_context();self.dispatch(c,'review_context:S1')
        self.dispatch(c,'finish');c.persist()
        self.assertTrue(c.meta['complete'])
        candidate=c.candidates()[0]
        self.assertEqual(candidate['status'],'candidate')
        self.assertFalse(candidate['human_verified'])
        self.assertFalse(candidate['document_coverage']['cross_chunk_review_required'])
        self.assertEqual(read(c.root/'verified_events.json'),[])
        review=read(c.root/'document_coverage/S1.json')['context_review']
        self.assertTrue(review['complete']);self.assertEqual(review['version'],1)
        windows=review['records'][0]['windows']
        self.assertEqual([w['chunk_index'] for w in windows],[1,2,3])
        for w in windows:
            for q in w['quotes']:
                self.assertEqual(c.sources['S1']['text'][q['start']:q['end']],q['text'])
        summary=[a.args[1] for a in c.model.call.call_args_list if a.args[1].get('stage')=='cross_chunk_summary'][0]
        self.assertEqual(len(summary['findings']),3)

    def test_distant_conflict_cannot_be_waived_by_summary(self):
        c=self.ready_for_context()
        def conflicting(role,payload,key):
            result=self.context_answers(role,payload,key)
            if payload.get('stage')=='cross_chunk_scan' and payload['document_window']['index']==3:
                result={'relation':'conflict','quotes':[TEXT],'issues':['Distant heading changes date interpretation']}
            return result
        c.model.call=Mock(side_effect=conflicting)
        self.dispatch(c,'review_context:S1');c.persist()
        self.assertEqual(c.states['S1']['stage'],'needs_decision')
        self.assertTrue(c.sources['S1']['cross_chunk_review_required'])
        self.assertEqual(classify(c.candidates()[0])[0],'leads')
        self.assertFalse(c.meta['complete'])

    def test_uncertain_or_absent_support_cannot_pass(self):
        for relation in ('uncertain','unrelated'):
            with self.subTest(relation=relation):
                c=self.ready_for_context()
                c.model.call=Mock(side_effect=lambda role,payload,key:
                    {'relation':relation,'quotes':[],'issues':[]} if payload.get('stage')=='cross_chunk_scan'
                    else {'verdict':'pass','issues':[]})
                self.dispatch(c,'review_context:S1')
                self.assertEqual(c.states['S1']['check']['verdict'],'human')
                self.assertEqual(c.candidates()[0]['status'],'needs_review')

    def test_cross_context_quote_outside_current_window_is_rejected(self):
        c=self.ready_for_context()
        c.model.call=Mock(return_value={'relation':'support','quotes':[TEXT],'issues':[]})
        self.dispatch(c,'review_context:S1');c.persist()
        review=read(c.root/'document_coverage/S1.json')['context_review']
        self.assertFalse(review['complete'])
        self.assertEqual(len(review['records'][0]['windows']),1)
        self.assertTrue(c.states['S1']['failed'])
        self.assertEqual(c.candidates()[0]['status'],'needs_review')

    def test_budget_failure_preserves_progress_without_promoting(self):
        c=self.ready_for_context()
        del c.model.call  # Exercise the real shared budget gate, after fixture setup.
        c.config['max_calls']=1
        c.model.replay={'checker:S1:context:v1:record:1:chunk:1':
                        {'relation':'support','quotes':[TEXT],'issues':[]}}
        self.dispatch(c,'review_context:S1');c.persist()
        review=read(c.root/'document_coverage/S1.json')['context_review']
        self.assertFalse(review['complete'])
        self.assertEqual(len(review['records'][0]['windows']),1)
        self.assertFalse(c.meta['complete'])
        self.assertTrue(c.sources['S1']['cross_chunk_review_required'])

    def test_rework_invalidates_successful_context_review(self):
        c=self.ready_for_context();self.dispatch(c,'review_context:S1')
        c.states['S1']['stage']='needs_decision'
        c.states['S1']['check']={'verdict':'rework','issues':['New finding']}
        self.dispatch(c,'rework:S1');c.persist()
        self.assertEqual(c.states['S1']['version'],2)
        self.assertNotIn('context_review',c.states['S1']['document_coverage'])
        self.assertTrue(c.sources['S1']['cross_chunk_review_required'])
        self.assertEqual(c.candidates()[0]['status'],'needs_review')
        self.assertTrue(any(e['stage']=='document_context' and 'resolved_by_revision' not in e for e in c.errors))

    def test_oversized_summary_stays_unresolved_without_truncation(self):
        c=self.ready_for_context();c.config['max_context_review_chars']=1000
        self.dispatch(c,'review_context:S1')
        self.assertEqual(c.states['S1']['check']['verdict'],'human')
        self.assertFalse(any(a.args[1].get('stage')=='cross_chunk_summary' for a in c.model.call.call_args_list))
