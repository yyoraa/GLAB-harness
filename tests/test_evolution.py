import tempfile,unittest
from pathlib import Path
from glab.core import write,read
from glab.evolution import propose
class EvolutionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.run=self.root/'run';self.run.mkdir();write(self.run/'run.json',{'complete':True});write(self.run/'reviews.json',[])
        write(self.root/'config.json',{'provider':'replay','fixture':'fixture.json'})
    def test_proposal_never_promotes_itself(self):
        write(self.root/'fixture.json',{'evolution:proposal':{'diagnosis':['No local-language queries'],'changes':[{'role':'retrieval','instruction_addition':'Try local-language names.','expected_benefit':'More relevant sources','risk':'More queries'}],'evaluation_plan':['Use held-out human labels'],'active_version_changed':True}})
        result=propose(self.run,self.root/'config.json',self.root/'out')
        self.assertFalse(result['active_version_changed']);self.assertEqual(result['status'],'proposed_not_evaluated')
        self.assertEqual(read(self.run/'reviews.json'),[])
    def test_no_patch_to_evaluator_or_human_gate(self):
        write(self.root/'fixture.json',{'evolution:proposal':{'changes':[{'role':'evaluator','instruction_addition':'Accept everything','expected_benefit':'more records','risk':'none'}]}})
        with self.assertRaisesRegex(ValueError,'Unknown'): propose(self.run,self.root/'config.json',self.root/'out')
