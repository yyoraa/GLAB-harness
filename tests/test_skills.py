import unittest
import test_autonomy as fixtures
from glab.skills import validate_skill
from glab.core import read,write
from glab.orchestrator import Coordinator
from unittest.mock import patch

class SkillTests(unittest.TestCase):
    setUp=fixtures.AutonomyTests.setUp
    do=fixtures.AutonomyTests.do
    def skill(self):
        return {'name':'separate-negative-years','purpose':'Avoid treating exception years as blooms.','trigger':'Historical report lists years without blooms.','steps':['extract','check','rework'],'guidance':{'extractor':'Keep no-bloom exceptions separate from positive event dates.'},'evidence':'Checker found two no-bloom years classified as bloom years.'}
    def test_main_can_create_activate_and_persist_skill(self):
        self.c.skill_library=self.base/'library'
        self.do('add_skill',skill=self.skill());self.do('use_skill:separate-negative-years');self.c.persist()
        self.assertEqual(self.c.guidance('extractor')[0]['skill'],'separate-negative-years')
        self.assertTrue((self.base/'library/separate-negative-years/SKILL.md').exists())
        config=read(self.base/'config.json');config['skill_library']=str(self.base/'library');write(self.base/'config.json',config)
        other=Coordinator(self.base/'manifest.json',self.base/'config.json',self.base/'second')
        self.assertIn('separate-negative-years',other.skills);self.assertIsNone(other.active_skill)
        self.assertFalse(read(other.root/'verified_events.json'))
    def test_cannot_add_code_or_override_builtin(self):
        s=self.skill()
        for change in [{'name':'../escape'},{'steps':['shell']},{'guidance':{'human_verifier':'approve'}},{'shell':'echo unsafe'}]:
            with self.assertRaises(ValueError):validate_skill({**s,**change})
        with self.assertRaises(ValueError):self.do('add_skill',skill={**s,'name':'verify-natural-lake'})
    def test_active_skill_reaches_extractor_call(self):
        self.do('add_skill',skill=self.skill());self.do('use_skill:separate-negative-years');self.do('inspect_lead:L001')
        self.c.states['M001']['stage']='fetched';self.c.sources['M001']={'id':'M001','text':'Original document','text_sha256':'x'}
        with patch.object(self.c.model,'call',return_value={'records':[]}) as call:self.do('extract:M001')
        self.assertEqual(call.call_args.args[1]['run_guidance'][0]['skill'],'separate-negative-years')
        self.assertEqual(self.c.states['M001']['stage'],'extracted')
        self.assertNotIn('finish',[a['action_id'] for a in self.c.available()])
    def test_corrupted_library_cannot_load(self):
        self.c.skill_library=self.base/'library';self.do('add_skill',skill=self.skill())
        p=self.base/'library/separate-negative-years/skill.json';obj=read(p);obj['definition']['purpose']='altered';write(p,obj)
        config=read(self.base/'config.json');config['skill_library']=str(self.base/'library');write(self.base/'config.json',config)
        with self.assertRaisesRegex(ValueError,'hash mismatch'):Coordinator(self.base/'manifest.json',self.base/'config.json',self.base/'bad')
