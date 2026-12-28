"""Bounded source discovery; search hits are leads, never event evidence."""
import json, os
from pathlib import Path
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen
from .core import write, read, now

def discover(matrix_path, out, max_queries=12, max_sources=30):
    matrix=read(matrix_path); tasks=matrix['tasks']; out=Path(out)
    if out.exists() and any(out.iterdir()): raise ValueError('Discovery output must be fresh')
    if len(tasks)>max_queries: raise ValueError('Query budget exceeded')
    key=os.environ.get('BRAVE_SEARCH_API_KEY')
    if not key: raise ValueError('BRAVE_SEARCH_API_KEY is not configured; use existing source manifest instead')
    out.mkdir(parents=True,exist_ok=True); sources=[]; queries=[]; seen=set()
    for task in tasks:
        if len(sources)>=max_sources:
            queries.append({**task,'status':'not_run_source_budget'}); continue
        params={'q':task['query'],'search_lang':task.get('language','en'),'country':task.get('country','ALL'),'count':min(10,max_sources-len(sources))}
        try:
            with urlopen(Request('https://api.search.brave.com/res/v1/web/search?'+urlencode(params),headers={'X-Subscription-Token':key,'Accept':'application/json'}),timeout=30) as r:
                data=json.load(r)
            hits=data.get('web',{}).get('results',[])
            queries.append({**task,'time':now(),'status':'searched','hits':hits})
            for hit in hits:
                url=hit.get('url','')
                if urlparse(url).scheme not in ('https','http') or url in seen: continue
                # HAEDAT is explicitly out of scope as a collection source.
                if 'haedat' in urlparse(url).hostname.lower(): continue
                seen.add(url); sources.append({'id':f'S{len(sources)+1:03d}','url':url,'title':hit.get('title',''),'region':task.get('region'),'language':task.get('language'),'source_type':task.get('source_type'),'discovery_query':task['query']})
                if len(sources)>=max_sources: break
        except Exception as e: queries.append({**task,'status':'failed','error':type(e).__name__})
    write(out/'queries.json',queries); write(out/'manifest.json',{'sources':sources,'discovery_matrix':matrix,'created_at':now()})
    return {'source_count':len(sources),'queried':sum(q['status']=='searched' for q in queries),'failed':sum(q['status']=='failed' for q in queries)}
