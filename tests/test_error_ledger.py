import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from glab.core import read, write
from glab.error_ledger import add_candidate, confirm, reject, load_ledger, select, import_run
from glab.orchestrator import Coordinator
from glab.evolution_gate import evaluate, promote, rollback
from test_evolution_gate import event


def entry(error_id='E001', correction='1984 was a no-bloom year'):
    return {'error_id':error_id,'run_id':'older-run','role':'extractor',
            'error_type':'negation_misread','bad_output':'1984 recorded as bloom',
            'gold_correction':correction,'source_evidence':'official report, historical paragraph',
            'status':'candidate','candidate_fix':'Check negated exception years',
            'evaluation':None,'promoted_version':None,
            'scope':{'regions':['Japan'],'lakes':['Lake Biwa'],'source_types':['government'],
                     'terms':['no-bloom']}}


class ErrorLedgerTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name); self.ledger=self.root/'error_ledger.jsonl'
        write(self.root/'fixture.json',{})
        write(self.root/'config.json',{'provider':'replay','fixture':'fixture.json',
                                      'error_ledger':'error_ledger.jsonl','max_sources':0,
                                      'autonomous_remediation':True})
        self.manifest={'objective':'Search Lake Biwa government no-bloom exceptions',
                       'regions':['Japan'],'sources':[]}
        write(self.root/'manifest.json',self.manifest)

    def coordinator(self, name):
        return Coordinator(self.root/'manifest.json',self.root/'config.json',self.root/name)

    def test_candidate_not_injected_but_confirmed_survives_new_run(self):
        add_candidate(self.ledger,entry())
        first=self.coordinator('first')
        self.assertEqual(first.state_payload([])['confirmed_error_lessons'],[])
        confirm(self.ledger,'E001','researcher','Checked original sentence')
        second=self.coordinator('second')
        lessons=second.state_payload([])['confirmed_error_lessons']
        self.assertEqual([x['error_id'] for x in lessons],['E001'])
        self.assertEqual(read(second.root/'error_ledger_context.json')['confirmed_lessons'],lessons)
        self.assertEqual(len(load_ledger(self.ledger)),1)

    def test_scope_and_prompt_budget(self):
        confirmed=dict(entry(),status='confirmed_by_human')
        self.assertEqual(select([confirmed],{'objective':'Lake Biwa report','regions':['Japan']}),select([confirmed],{'objective':'Lake Biwa report','regions':['Japan']},max_chars=2200))
        self.assertEqual(select([confirmed],{'objective':'Other lake','regions':['France']}),[])
        self.assertEqual(select([confirmed],self.manifest,max_chars=20),[])
        self.assertEqual(len(select([confirmed]*10,self.manifest,max_entries=2)),2)

    def test_duplicate_conflict_and_unconfirmed_ref_blocked(self):
        add_candidate(self.ledger,entry())
        with self.assertRaisesRegex(ValueError,'Duplicate'):
            add_candidate(self.ledger,entry())
        with self.assertRaisesRegex(ValueError,'Conflicting'):
            add_candidate(self.ledger,entry('E002','1984 was a bloom year'))
        self.assertEqual(len(load_ledger(self.ledger)),1)
        coord=self.coordinator('run')
        with self.assertRaisesRegex(ValueError,'error_id'):
            coord.dispatch({'action_id':'adapt_strategy','reason':'Use memory',
                            'strategy':{'role':'extractor','guidance':'Check exception years',
                                        'evidence':'E001','error_ids':['E001']}},coord.available())

    def test_rejected_error_is_not_retrieved(self):
        add_candidate(self.ledger,entry())
        reject(self.ledger,'E001','researcher','False alarm after reading source')
        self.assertEqual(load_ledger(self.ledger)[0]['status'],'rejected_by_human')
        self.assertEqual(self.coordinator('run').error_lessons,[])

    def test_confirmed_id_traces_run_guidance(self):
        add_candidate(self.ledger,entry())
        confirm(self.ledger,'E001','researcher','Verified source')
        coord=self.coordinator('run')
        coord.dispatch({'action_id':'adapt_strategy','reason':'Apply confirmed correction',
                        'strategy':{'role':'extractor','guidance':'Check exception years',
                                    'evidence':'E001','error_ids':['E001']}},coord.available())
        self.assertEqual(coord.guidance('extractor')[0]['error_ids'],['E001'])

    def test_run_findings_become_candidates_until_human_corrects_them(self):
        coord=self.coordinator('run')
        coord.rejections.append({'step':1,'error':'Missing strategy'})
        coord.persist()
        candidates=read(coord.root/'error_candidates.json')
        self.assertEqual(len(candidates),1)
        self.assertEqual(candidates[0]['status'],'candidate')
        self.assertEqual(import_run(self.ledger,coord.root),[candidates[0]['error_id']])
        self.assertEqual(import_run(self.ledger,coord.root),[])
        with self.assertRaisesRegex(ValueError,'Human correction'):
            confirm(self.ledger,candidates[0]['error_id'],'researcher','Verified')
        confirm(self.ledger,candidates[0]['error_id'],'researcher','Verified',
                'Include required strategy fields','Original decision schema and rejection log')
        self.assertEqual(load_ledger(self.ledger)[0]['status'],'confirmed_by_human')


class LedgerEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.ledger=self.root/'errors.jsonl'
        add_candidate(self.ledger,entry());confirm(self.ledger,'E001','researcher','Verified')
        write(self.root/'config.json',{'provider':'test_live','model':'same-model',
                                      'max_calls':20,'error_ledger':'errors.jsonl'})
        write(self.root/'proposal.json',{'status':'proposed_not_evaluated',
              'active_version_changed':False,'changes':[{'role':'extractor',
              'instruction_addition':'Check negations','expected_benefit':'better precision',
              'risk':'lower recall'}]})
        for split,ids in [('dev',['D1','D2']),('holdout',['H1'])]:
            write(self.root/f'{split}.manifest.json',{'sources':[{'id':i} for i in ids]})
            write(self.root/f'{split}.gold.json',{'created_by':'human','independent':True,
                  'source_ids':ids,'annotations':[{'source_id':i,'lake':i,'country':'X',
                  'date':'2025','event_id':i} for i in ids]})

    def evaluate(self,side_effect):
        with patch('glab.evolution_gate.run',side_effect=side_effect):
            return evaluate(self.root/'proposal.json',self.root/'config.json',
                            self.root/'dev.manifest.json',self.root/'dev.gold.json',
                            self.root/'holdout.manifest.json',self.root/'holdout.gold.json',
                            self.root/'evaluation')

    def fake_run(self,manifest,config,out,mode):
        cfg=read(config)
        self.assertEqual(cfg['error_ledger'],str(self.ledger))
        split='holdout' if 'holdout' in str(manifest) else 'dev'
        candidate='role_prompt_additions' in cfg
        ids=['H1'] if split=='holdout' else ['D1','D2'] if candidate else ['D1']
        write(Path(out)/'candidates.json',[event(i,i,'2025') for i in ids])
        write(Path(out)/'groups.json',[])
        return {'complete':True,'execution':'live_model','calls':1}

    def test_ledger_snapshot_promotion_and_rollback(self):
        report=self.evaluate(self.fake_run)
        self.assertTrue(report['gate_passed'])
        active=promote(self.root/'evaluation',self.root/'registry','researcher','Reviewed evidence')
        self.assertEqual(read(active['config_path'])['error_ledger'],str(self.ledger))
        restored=rollback(self.root/'registry','researcher','Regression')
        self.assertEqual(read(restored['config_path'])['error_ledger'],str(self.ledger))

    def test_ledger_mutation_blocks_evaluation(self):
        def changing_run(*args):
            result=self.fake_run(*args)
            add_candidate(self.ledger,{**entry('E003'), 'source_evidence':'different official source'})
            return result
        with self.assertRaisesRegex(ValueError,'changed during'):
            self.evaluate(changing_run)

    def test_ledger_mutation_blocks_promotion(self):
        self.evaluate(self.fake_run)
        add_candidate(self.ledger,{**entry('E003'), 'source_evidence':'different official source'})
        with self.assertRaisesRegex(ValueError,'ledger changed'):
            promote(self.root/'evaluation',self.root/'registry','researcher','Reviewed evidence')
