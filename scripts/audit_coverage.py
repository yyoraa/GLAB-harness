"""Independent geographic re-search, kept separate from document evidence audit."""
import argparse,sys,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from glab.core import Model,PROMPTS,read,write,now
from urllib.parse import urlparse
p=argparse.ArgumentParser();p.add_argument('--config',required=True);p.add_argument('--out',required=True);a=p.parse_args();root=Path(a.out)
if root.exists() and any(root.iterdir()):raise ValueError('Use fresh output directory')
root.mkdir(parents=True,exist_ok=True);config=read(a.config)
if config.get('provider')!='codex_cli':raise ValueError('Search-enabled provider required')
PROMPTS['coverage_auditor']='''You are the independent coverage-audit mode of the Auditor. You have NOT seen the primary retrieval results. Search for documented bloom events in natural lakes, prioritizing overlooked countries and local languages. Scope: only natural lakes, all historical years, all algal taxa; no HAEDAT, reservoirs, rivers, marine waters or artificial ponds. Do not infer a bloom solely from chlorophyll or fish kill. Use up to 6 search queries total. Return JSON {"queries":[strings],"sources":[{"url":"https://...","title":"...","country":"...","language":"...","lake":"...","why_candidate":"brief evidence of actual bloom","natural_status":"supported/unknown","access":"body_read/snippet_only/inaccessible","gap":"what still needs checking"}],"gaps":[strings]}. Return at most 8 source leads. Only claim body_read if you actually opened and inspected original text. Do not assert event truth or global completeness. These are independent search leads, not validated event records. Prefer government, original scientific papers and reliable local news. No long quotes.'''
m=Model(config,root);result=m.call('coverage_auditor',{'objective':'Independently search for natural-lake bloom documentary leads across Asia, Africa, Latin America and Oceania; use multiple languages and report failures. No source list from primary run is provided.','query_budget':6,'source_limit':8},'independent')
if not isinstance(result.get('queries'),list) or len(result['queries'])>6 or not isinstance(result.get('sources'),list) or len(result['sources'])>8:raise ValueError('Invalid audit counts')
for s in result['sources']:
 u=urlparse(s.get('url',''))
 if u.scheme not in ('https','http') or not u.hostname or 'haedat' in u.hostname.lower():raise ValueError('Invalid audit URL')
result.update(status='independent_unverified_leads',human_verified=False,time=now());write(root/'coverage-audit.json',result);write(root/'run.json',{'model':config['model'],'calls':m.calls,'actual_reported_tokens':m.actual_tokens});print(json.dumps(result,ensure_ascii=False,indent=2))
