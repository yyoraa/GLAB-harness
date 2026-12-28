"""Startup literature reconnaissance; outputs leads, never verified events."""
from pathlib import Path
from urllib.parse import urlparse
from .core import Model, PROMPTS, read, write, now

PROMPTS['literature_scout'] = '''You are the Literature Scout, a startup agent for global freshwater LAKE algal bloom reconstruction. Before event retrieval, search for existing reviews, systematic syntheses, global lake inventories and open datasets. Use actual web search within query_budget. Prefer publisher, author repository and official dataset pages. No HAEDAT. Do not restrict to cyanobacteria only. Return JSON {"queries":[strings],"papers":[{"title":"...","url":"https://...","doi":"... or empty","scope":"...","reuse":"specific reusable bibliography, lake list, query method or data","access_status":"metadata_only/full_text/data_link_found/data_checked","data_url":"https://... or null","limitations":[strings]}],"planning_hints":[strings],"gaps":[strings]}. Return at most paper_limit papers. Distinguish a review's cited references from its full bibliometric corpus; never claim to possess the full list from a reported count. Describe data availability as unverified unless inspected. Do not guess download URLs. Remote-sensing bloom products are not independent documentary ground truth; method papers and broad reviews are leads, not event labels. Include access failures. Do not claim exhaustive coverage or invent human labels. Main will use your report to prioritize small source-level tasks; region/language budgets remain binding.'''

def scout(model, objective, config):
    if config.get('provider') not in ('codex_cli','replay'):
        raise ValueError('Literature Scout requires a search-enabled codex_cli provider (or replay for tests)')
    query_limit=config.get('literature_query_budget',4); paper_limit=config.get('literature_paper_limit',6)
    if type(query_limit)!=int or not 1<=query_limit<=12 or type(paper_limit)!=int or not 1<=paper_limit<=20:
        raise ValueError('Invalid literature budget')
    result=model.call('literature_scout',{'objective':objective,'query_budget':query_limit,'paper_limit':paper_limit},'startup')
    for field in ('queries','planning_hints','gaps'):
        if not isinstance(result.get(field),list) or not all(isinstance(v,str) for v in result[field]):
            raise ValueError('Invalid literature '+field)
    if len(result['queries'])>query_limit: raise ValueError('Literature query budget exceeded')
    if not isinstance(result.get('papers'),list) or len(result['papers'])>paper_limit: raise ValueError('Invalid literature paper count')
    for p in result['papers']:
        if not isinstance(p,dict): raise ValueError('Invalid paper')
        for field in ('title','url','scope','reuse'):
            if not isinstance(p.get(field),str) or not p[field].strip(): raise ValueError('Missing paper '+field)
        for url in (p['url'],p.get('data_url')):
            if url is not None and (not isinstance(url,str) or urlparse(url).scheme not in ('http','https') or not urlparse(url).hostname or 'haedat' in urlparse(url).hostname.lower()):
                raise ValueError('Invalid or excluded literature URL')
        if p.get('access_status') not in ('metadata_only','full_text','data_link_found','data_checked'): raise ValueError('Invalid literature access status')
        if p['access_status'] in ('data_link_found','data_checked') and not p.get('data_url'): raise ValueError('Data availability requires a source link')
        if not isinstance(p.get('limitations'),list) or not all(isinstance(v,str) for v in p['limitations']): raise ValueError('Missing limitations')
    result.update(status='unverified_planning_leads',human_verified=False,time=now())
    return result

def run_scout(manifest_path,config_path,out):
    config=read(config_path); manifest=read(manifest_path); root=Path(out)
    if root.exists() and any(root.iterdir()): raise ValueError('Use fresh output directory')
    root.mkdir(parents=True,exist_ok=True)
    if config.get('provider')=='replay': config['fixture']=str((Path(config_path).resolve().parent/config['fixture']).resolve())
    model=Model(config,root); result=scout(model,manifest.get('objective','Global lake algal bloom evidence'),config)
    write(root/'literature.json',result)
    write(root/'run.json',{'model':config.get('model'),'reasoning_effort':config.get('reasoning_effort'),'calls':model.calls,'actual_reported_tokens':model.actual_tokens,'stage':'literature_only','human_verified':False})
    return result
