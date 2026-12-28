import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from glab.core import read,write
from glab.literature import scout
from glab.orchestrator import Coordinator

class LiteratureTests(unittest.TestCase):
    def report(self):
        return {'queries':['global lake bloom review'],'papers':[{'title':'Review','url':'https://example.org/paper','scope':'lakes','reuse':'reference leads','access_status':'metadata_only','data_url':None,'limitations':['No list downloaded']}],'planning_hints':['Check regional gaps'],'gaps':['No full bibliography']}
    def setup_coordinator(self,root):
        write(root/'m.json',{'sources':[]});write(root/'fixture.json',{})
        write(root/'c.json',{'provider':'replay','fixture':'fixture.json','literature_bootstrap':True,'max_steps':1})
        return Coordinator(root/'m.json',root/'c.json',root/'out')
    def test_startup_handoff_precedes_main_without_promoting_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);c=self.setup_coordinator(root);seen=[]
            def call(role,payload,key):
                seen.append(role)
                if role=='literature_scout':return self.report()
                self.assertEqual(payload['literature_scout_report']['status'],'unverified_planning_leads')
                self.assertEqual(payload['sources'],[])
                return {'action_id':'finish','reason':'No source tasks in this integration fixture'}
            with patch.object(c.model,'call',side_effect=call):r=c.execute()
            self.assertEqual(seen,['literature_scout','main']);self.assertTrue(r['complete'])
            self.assertEqual(read(root/'out/verified_events.json'),[])
            self.assertEqual(read(root/'out/candidates.json'),[])
    def test_scout_failure_is_visible_and_main_does_not_silently_skip(self):
        with tempfile.TemporaryDirectory() as tmp:
            c=self.setup_coordinator(Path(tmp))
            with patch.object(c.model,'call',side_effect=RuntimeError('Search unavailable')) as call:r=c.execute()
            self.assertFalse(r['complete']);self.assertEqual(call.call_count,1)
            self.assertEqual(c.errors[0]['stage'],'literature_scout')
    def test_no_claimed_data_without_url(self):
        from unittest.mock import Mock
        result=self.report();result['papers'][0]['access_status']='data_checked'
        model=Mock();model.call.return_value=result
        with self.assertRaisesRegex(ValueError,'source link'):scout(model,'task',{'provider':'replay'})
    def test_searchless_provider_is_rejected(self):
        from unittest.mock import Mock
        with self.assertRaisesRegex(ValueError,'search-enabled'):scout(Mock(),'task',{'provider':'openai'})
