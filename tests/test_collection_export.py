import unittest
from glab.collection_export import classify
from glab.core import validate
from test_pipeline import record,TEXT
class CollectionTests(unittest.TestCase):
    def test_unknown_natural_origin_is_not_main_event(self):
        self.assertEqual(classify({'record':record()})[0],'leads')
    def test_reservoir_is_excluded_despite_name(self):
        r=record();r.update(waterbody_type='reservoir',natural_lake={'status':'supported','quote':'Lake'})
        self.assertEqual(classify({'record':r})[0],'excluded')
    def test_natural_evidence_and_bloom_needed(self):
        r=record();r['natural_lake']={'status':'supported','quote':'natural lake'}
        self.assertEqual(classify({'record':r})[0],'events')
        r['kind']='non_bloom';self.assertEqual(classify({'record':r})[0],'leads')
    def test_extended_fields_need_verbatim_quotes(self):
        r=record();r['natural_lake']={'status':'supported','quote':'invented natural origin'}
        self.assertIn('natural_lake: missing verbatim evidence',validate(r,{'text':TEXT}))

    def test_pdf_conversion_keeps_original_bytes(self):
        import tempfile,subprocess
        from pathlib import Path
        from unittest.mock import patch
        from glab.core import fetch
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);raw=b'%PDF-1.4 test fixture';(root/'source.pdf').write_bytes(raw)
            converted=subprocess.CompletedProcess([],0,b'Natural lake bloom report with enough original text for evidence extraction.',b'')
            with patch('glab.core.subprocess.run',return_value=converted):
                source=fetch({'id':'PDF1','path':'source.pdf'},root,root/'out')
            self.assertEqual((root/'out/sources/PDF1.raw').read_bytes(),raw)
            self.assertIn('Natural lake bloom',source['text'])

    def test_large_freshwater_is_not_natural_origin_proof(self):
        r=record();r['natural_lake']={'status':'supported','quote':"Africa's largest tropical freshwater lake"}
        self.assertEqual(classify({'record':r})[0],'leads')

    def test_origin_join_requires_alias_and_source_context(self):
        from glab.collection_export import match_origin
        reg=[{'status':'source_checked_by_assistant_not_human','source_sha256':'abc','quote':'natural lake','aliases':['Lake Biwa'],'event_hosts':['example.jp'],'country':'Japan','lake_id':'JP:Biwa'}]
        self.assertIsNotNone(match_origin({'lake':'Lake Biwa','country':None},{'url':'https://example.jp/event'},reg))
        self.assertIsNone(match_origin({'lake':'Lake Biwa','country':'elsewhere'},{'url':'https://example.jp/event'},reg))
        self.assertIsNone(match_origin({'lake':'Lake Biwa','country':None},{'url':'https://other.example/event'},reg))

    def test_fetched_but_empty_source_is_preserved(self):
        import tempfile
        from pathlib import Path
        from glab.core import write
        from glab.collection_export import collect
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'run';root.mkdir()
            write(root/'sources.json',[{'id':'S1','url':'https://example.org/report','title':'Report'}])
            write(root/'candidates.json',[]);write(root/'run.json',{})
            write(root/'coverage.json',{'tasks':{},'search_reports':{},'discovered_sources':[]})
            result=collect(root,Path(tmp)/'export')
            self.assertEqual(result['tables']['leads'],1)
            self.assertEqual(result['tables']['events'],0)
