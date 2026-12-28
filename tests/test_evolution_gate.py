import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from glab.core import Model, read, write
from glab.evolution_gate import candidate_config, evaluate, promote, rollback, score


def event(source_id, lake, date):
    return {'id': source_id + '-001', 'source_id': source_id,
            'record': {'kind': 'bloom_event', 'lake': lake, 'country': 'X',
                       'dates': [{'role': 'occurrence', 'value': date}]}}


class EvolutionGateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.baseline = {'provider': 'test_live', 'model': 'same-model',
                         'max_calls': 20, 'max_tokens': 100000}
        self.proposal = {'status': 'proposed_not_evaluated', 'active_version_changed': False,
                         'changes': [{'role': 'extractor', 'instruction_addition': 'Check local names.',
                                      'expected_benefit': 'better recall', 'risk': 'false matches'}]}
        write(self.root / 'baseline.json', self.baseline)
        write(self.root / 'proposal.json', self.proposal)
        write(self.root / 'dev.json', {'sources': [{'id': 'D1'}, {'id': 'D2'}]})
        write(self.root / 'holdout.json', {'sources': [{'id': 'H1'}]})
        write(self.root / 'dev-gold.json', {'created_by': 'human', 'independent': True, 'source_ids': ['D1', 'D2'],
              'annotations': [
                  {'source_id': 'D1', 'lake': 'A', 'country': 'X', 'date': '2025', 'event_id': 'E1'},
                  {'source_id': 'D2', 'lake': 'B', 'country': 'X', 'date': '2025', 'event_id': 'E2'}]})
        write(self.root / 'holdout-gold.json', {'created_by': 'human', 'independent': True, 'source_ids': ['H1'],
              'annotations': [{'source_id': 'H1', 'lake': 'C', 'country': 'X',
                               'date': '2025', 'event_id': 'E3'}]})

    def _evaluate(self, fake_run):
        with patch('glab.evolution_gate.run', side_effect=fake_run):
            return evaluate(self.root / 'proposal.json', self.root / 'baseline.json',
                            self.root / 'dev.json', self.root / 'dev-gold.json',
                            self.root / 'holdout.json', self.root / 'holdout-gold.json',
                            self.root / 'evaluation')

    def test_candidate_changes_only_role_advice(self):
        candidate = candidate_config(self.proposal, self.baseline)
        self.assertEqual(candidate['max_calls'], self.baseline['max_calls'])
        self.assertIn('Check local names.', candidate['role_prompt_additions']['extractor'])
        bad = dict(self.proposal)
        bad['changes'] = [{**self.proposal['changes'][0], 'role': 'evaluator'}]
        with self.assertRaisesRegex(ValueError, 'role'):
            candidate_config(bad, self.baseline)

    def test_candidate_advice_reaches_model_without_replacing_fixed_rules(self):
        write(self.root / 'fixture.json', {'extractor:one': {'records': []}})
        config = {'provider': 'replay', 'fixture': str(self.root / 'fixture.json'),
                  'role_prompt_additions': {'extractor': 'Check local names.'}}
        model = Model(config, self.root / 'prompt-run')
        model.call('extractor', {'source': 'example'}, 'one')
        prompt = read(self.root / 'prompt-run/calls/0001-extractor.request.json')['system']
        self.assertIn('Check local names.', prompt)
        self.assertIn('human-verification gates', prompt)

    def test_paired_live_gate_and_rollback(self):
        def fake_run(manifest, config, out, mode):
            cfg = read(config)
            self.assertEqual(cfg['max_calls'], 20)
            candidate = 'role_prompt_additions' in cfg
            split = 'holdout' if 'holdout' in str(manifest) else 'dev'
            candidates = ([event('H1', 'C', '2025')] if split == 'holdout' else
                          [event('D1', 'A', '2025'), event('D2', 'B', '2025')] if candidate
                          else [event('D1', 'A', '2025')])
            write(Path(out) / 'candidates.json', candidates)
            write(Path(out) / 'groups.json', [])
            return {'complete': True, 'execution': 'live_model', 'calls': 1,
                    'actual_reported_tokens': 10}
        report = self._evaluate(fake_run)
        self.assertTrue(report['gate_passed'])
        active = promote(self.root / 'evaluation', self.root / 'registry', 'researcher', 'Reviewed samples')
        self.assertIn('Check local names.', read(active['config_path'])['role_prompt_additions']['extractor'])
        restored = rollback(self.root / 'registry', 'researcher', 'Regression observed')
        self.assertEqual(read(restored['config_path']), self.baseline)

    def test_replay_cannot_promote_even_if_scores_improve(self):
        def fake_run(manifest, config, out, mode):
            split = 'holdout' if 'holdout' in str(manifest) else 'dev'
            write(Path(out) / 'candidates.json',
                  [event('H1', 'C', '2025')] if split == 'holdout' else
                  [event('D1', 'A', '2025'), event('D2', 'B', '2025')])
            write(Path(out) / 'groups.json', [])
            return {'complete': True, 'execution': 'fixture_replay'}
        report = self._evaluate(fake_run)
        self.assertFalse(report['gate_passed'])
        with self.assertRaisesRegex(ValueError, 'gate'):
            promote(self.root / 'evaluation', self.root / 'registry', 'researcher', 'No')

    def test_pairwise_link_metric(self):
        run_dir = self.root / 'scored'
        write(run_dir / 'candidates.json', [event('D1', 'A', '2025'), event('D2', 'A', '2025')])
        write(run_dir / 'groups.json', [{'checker_approved': True,
                                        'record_ids': ['D1-001', 'D2-001']}])
        gold = {'source_ids': ['D1', 'D2'], 'annotations': [
            {'source_id': 'D1', 'lake': 'A', 'country': 'X', 'date': '2025', 'event_id': 'E1'},
            {'source_id': 'D2', 'lake': 'A', 'country': 'X', 'date': '2025', 'event_id': 'E1'}]}
        result = score(run_dir, gold)
        self.assertEqual(result['extraction']['f1'], 1.0)
        self.assertEqual(result['linking']['f1'], 1.0)
