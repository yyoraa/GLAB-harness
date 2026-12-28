import json, tempfile, unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from glab.discovery import discover
from glab.core import write, read
class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.root=Path(self.tmp.name)
        write(self.root/'matrix.json',{'tasks':[{'query':'lake bloom','language':'en','region':'test'}]})
    def test_dedup_exclusion_and_provenance(self):
        hits=[{'url':'https://example.org/article','title':'A'},{'url':'https://example.org/article','title':'duplicate'},{'url':'https://haedat.iode.org/event','title':'excluded'}]
        with patch.dict('os.environ',{'BRAVE_SEARCH_API_KEY':'test-key'}),patch('glab.discovery.urlopen',return_value=BytesIO(json.dumps({'web':{'results':hits}}).encode())):
            result=discover(self.root/'matrix.json',self.root/'out')
        self.assertEqual(result['source_count'],1)
        self.assertEqual(read(self.root/'out/manifest.json')['sources'][0]['discovery_query'],'lake bloom')
        self.assertNotIn('test-key',(self.root/'out/queries.json').read_text())
    def test_search_failure_preserves_coverage_log(self):
        with patch.dict('os.environ',{'BRAVE_SEARCH_API_KEY':'test-key'}),patch('glab.discovery.urlopen',side_effect=TimeoutError('private')):
            result=discover(self.root/'matrix.json',self.root/'out')
        self.assertEqual(result['failed'],1); self.assertEqual(read(self.root/'out/queries.json')[0]['status'],'failed')
    def test_query_budget(self):
        with self.assertRaisesRegex(ValueError,'Query budget'): discover(self.root/'matrix.json',self.root/'out',max_queries=0)
    def test_missing_search_key_is_explicit(self):
        with patch.dict('os.environ',{},clear=True):
            with self.assertRaisesRegex(ValueError,'not configured'): discover(self.root/'matrix.json',self.root/'out')
