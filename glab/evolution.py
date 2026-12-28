"""Propose a versioned change; no automatic promotion without independent labels."""
from pathlib import Path
from .core import Model,PROMPTS,read,write,digest,now

PROMPTS['evolution']='''You are the Evolution agent. Read run outcomes, validation failures, coverage gaps, reviewer feedback, and the confirmed_error_lessons snapshot if present. Only confirmed lessons may be treated as prior corrections; cite their error_id in your diagnosis when used. Propose a small next-version change to a role prompt or task-planning strategy. Return JSON {"diagnosis":[strings],"changes":[{"role":"literature_scout/main/retrieval/extractor/linker/checker/auditor","instruction_addition":"specific proposed instruction","expected_benefit":"testable hypothesis","risk":"possible regression"}],"evaluation_plan":[strings]}. Choose at most two changes, preserving required original evidence, human verification, fixed field definitions, budgets and immutable evaluation criteria. Do not claim measured improvement from self-assessment. Do not invent human labels. If evidence is insufficient, return no changes. This only proposes a candidate; it cannot modify the active system or accept itself.'''

def propose(run_path,config_path,out):
    root=Path(run_path); config=read(config_path); target=Path(out)
    if target.exists() and any(target.iterdir()): raise ValueError('Use fresh proposal directory')
    target.mkdir(parents=True,exist_ok=True)
    if config.get('provider')=='replay': config['fixture']=str((Path(config_path).resolve().parent/config['fixture']).resolve())
    payload={}
    for name in ('run','literature','errors','coverage','audit','main_rejections','reviews','group_reviews','error_ledger_context'):
        p=root/(name+'.json')
        if p.exists(): payload[name]=read(p)
    model=Model(config,target); result=model.call('evolution',payload,'proposal')
    changes=result.get('changes')
    if not isinstance(changes,list) or len(changes)>2: raise ValueError('Invalid candidate change count')
    for change in changes:
        if not isinstance(change,dict) or change.get('role') not in ('literature_scout','main','retrieval','extractor','linker','checker','auditor'): raise ValueError('Unknown target role')
        for field in ('instruction_addition','expected_benefit','risk'):
            if not isinstance(change.get(field),str) or not change[field].strip(): raise ValueError('Incomplete change proposal')
    result.update(status='proposed_not_evaluated',active_version_changed=False,independent_gold_available=False,
                  source_run_hash=digest(payload),time=now(),model=config.get('model'),reasoning_effort=config.get('reasoning_effort'),
                  required_next_step='Evaluate candidate and current version under fixed budgets on independently human-labeled development data; keep final test set isolated.')
    write(target/'proposal.json',result);return result
