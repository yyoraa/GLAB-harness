"""Summarize two bounded runs without treating model agreement as human truth."""
import argparse,json
from pathlib import Path
from datetime import datetime
from collections import Counter

def load(path):return json.loads(path.read_text())
def summarize(path):
    path=Path(path);r=load(path/'run.json')
    events=[json.loads(x) for x in (path/'trace.jsonl').read_text().splitlines()]
    calls=[e for e in events if e.get('kind')=='model_call']
    requests=list((path/'calls').glob('*-main.request.json'))
    return {'model':r['model'],'reasoning_effort':r['reasoning_effort'],'manifest_hash':r['manifest_hash'],
        'wall_seconds':(datetime.fromisoformat(r['finished_at'])-datetime.fromisoformat(r['started_at'])).total_seconds(),
        'calls':r['calls'],'main_steps':r['main_steps'],'actual_tokens':r['actual_reported_tokens'],
        'main_request_bytes':sum(p.stat().st_size for p in requests),
        'role_calls':dict(Counter(c['role'] for c in calls)),
        'complete':r['complete'],'errors':load(path/'errors.json'),
        'source_states':{k:{f:v.get(f) for f in ['stage','failed','audit_done','reworks','escalated','hard_errors']} for k,v in load(path/'state.json').items()},
        'records':[{'source_id':c['source_id'],'lake':c['record'].get('lake'),'kind':c['record'].get('kind'),
            'dates':[{k:v for k,v in d.items() if k!='quote'} for d in c['record'].get('dates',[])],
            'status':c['status'],'validation_errors':c['validation_errors'],'human_verified':c['human_verified']} for c in load(path/'candidates.json')],
        'audits':[{k:v for k,v in a.items() if k!='records'} for a in load(path/'audit.json')],
        'workflow_batches':load(path/'workflows.json') if (path/'workflows.json').exists() else [],
        'human_verified_events':len(load(path/'verified_events.json'))}

def main():
    p=argparse.ArgumentParser();p.add_argument('baseline');p.add_argument('fast');p.add_argument('--out',required=True);a=p.parse_args()
    b=summarize(a.baseline);f=summarize(a.fast)
    if b['manifest_hash']!=f['manifest_hash']:raise ValueError('Different input manifests')
    result={'baseline':b,'fast':f,'wall_speedup':b['wall_seconds']/f['wall_seconds'],
        'wall_reduction_fraction':1-f['wall_seconds']/b['wall_seconds'],
        'token_reduction_fraction':1-f['actual_tokens']/b['actual_tokens'],
        'note':'Single sequential configuration comparison on identical saved snapshots; no search/network timing, no human gold, no global throughput guarantee. Output differences require inspection.'}
    dest=Path(a.out);dest.parent.mkdir(parents=True,exist_ok=True);dest.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({k:v for k,v in result.items() if k not in ('baseline','fast')},indent=2))
if __name__=='__main__':main()
