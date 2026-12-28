import argparse, json, sys
from .core import run, decide, decide_group
from .discovery import discover
from .evolution import propose
from .evolution_gate import evaluate, promote, rollback
from .literature import run_scout
from .error_ledger import add_candidate, confirm, reject, import_run
from .core import read

def main():
    p=argparse.ArgumentParser(description='GLAB 多智能体事件重构与人工审核')
    sub=p.add_subparsers(dest='command',required=True)
    r=sub.add_parser('run'); r.add_argument('--manifest',required=True); r.add_argument('--config',required=True); r.add_argument('--out',required=True); r.add_argument('--mode',choices=['direct','fixed','rule_based','multi_agent'],default='multi_agent')
    l=sub.add_parser('scout'); l.add_argument('--manifest',required=True); l.add_argument('--config',required=True); l.add_argument('--out',required=True)
    d=sub.add_parser('discover'); d.add_argument('--matrix',required=True); d.add_argument('--out',required=True); d.add_argument('--max-queries',type=int,default=12); d.add_argument('--max-sources',type=int,default=30)
    e=sub.add_parser('propose'); e.add_argument('--run',required=True); e.add_argument('--config',required=True); e.add_argument('--out',required=True)
    ev=sub.add_parser('evolve-evaluate'); ev.add_argument('--proposal',required=True); ev.add_argument('--config',required=True); ev.add_argument('--dev-manifest',required=True); ev.add_argument('--dev-gold',required=True); ev.add_argument('--holdout-manifest',required=True); ev.add_argument('--holdout-gold',required=True); ev.add_argument('--out',required=True); ev.add_argument('--mode',choices=['direct','fixed','rule_based','multi_agent'],default='multi_agent')
    cy=sub.add_parser('evolve-cycle'); cy.add_argument('--run',required=True); cy.add_argument('--config',required=True); cy.add_argument('--dev-manifest',required=True); cy.add_argument('--dev-gold',required=True); cy.add_argument('--holdout-manifest',required=True); cy.add_argument('--holdout-gold',required=True); cy.add_argument('--out',required=True); cy.add_argument('--mode',choices=['direct','fixed','rule_based','multi_agent'],default='multi_agent')
    pm=sub.add_parser('evolve-promote'); pm.add_argument('--evaluation',required=True); pm.add_argument('--registry',required=True); pm.add_argument('--reviewer',required=True); pm.add_argument('--note',required=True)
    rb=sub.add_parser('evolve-rollback'); rb.add_argument('--registry',required=True); rb.add_argument('--reviewer',required=True); rb.add_argument('--note',required=True)
    la=sub.add_parser('error-add'); la.add_argument('--ledger',required=True); la.add_argument('--entry',required=True)
    li=sub.add_parser('error-import-run'); li.add_argument('--ledger',required=True); li.add_argument('--run',required=True)
    lc=sub.add_parser('error-confirm'); lc.add_argument('--ledger',required=True); lc.add_argument('--error-id',required=True); lc.add_argument('--reviewer',required=True); lc.add_argument('--note',required=True); lc.add_argument('--correction'); lc.add_argument('--source-evidence')
    lr=sub.add_parser('error-reject'); lr.add_argument('--ledger',required=True); lr.add_argument('--error-id',required=True); lr.add_argument('--reviewer',required=True); lr.add_argument('--note',required=True)
    a=sub.add_parser('review'); a.add_argument('--run',required=True); a.add_argument('--id',required=True); a.add_argument('--action',choices=['approve','reject','needs_evidence'],required=True); a.add_argument('--reviewer',required=True); a.add_argument('--note',required=True); a.add_argument('--fingerprint',required=True); a.add_argument('--group',action='store_true',help='Review a proposed event group')
    args=p.parse_args()
    try:
        if args.command=='run':
            result=run(args.manifest,args.config,args.out,args.mode); print(json.dumps(result,ensure_ascii=False,indent=2)); return 0 if result['complete'] else 2
        if args.command=='scout':
            result=run_scout(args.manifest,args.config,args.out); print(json.dumps(result,ensure_ascii=False,indent=2)); return 0
        if args.command=='propose':
            result=propose(args.run,args.config,args.out); print(json.dumps(result,ensure_ascii=False,indent=2)); return 0
        if args.command=='evolve-evaluate':
            result=evaluate(args.proposal,args.config,args.dev_manifest,args.dev_gold,args.holdout_manifest,args.holdout_gold,args.out,args.mode); print(json.dumps(result,ensure_ascii=False,indent=2)); return 0 if result['gate_passed'] else 2
        if args.command=='evolve-cycle':
            from pathlib import Path
            target=Path(args.out)
            result=propose(args.run,args.config,target/'proposal')
            if not result['changes']:
                print(json.dumps({'status':'no_candidate', 'proposal':result},ensure_ascii=False,indent=2)); return 2
            result=evaluate(target/'proposal'/'proposal.json',args.config,args.dev_manifest,args.dev_gold,args.holdout_manifest,args.holdout_gold,target/'evaluation',args.mode)
            print(json.dumps(result,ensure_ascii=False,indent=2)); return 0 if result['gate_passed'] else 2
        if args.command=='evolve-promote':
            result=promote(args.evaluation,args.registry,args.reviewer,args.note); print(json.dumps(result,ensure_ascii=False,indent=2)); return 0
        if args.command=='evolve-rollback':
            result=rollback(args.registry,args.reviewer,args.note); print(json.dumps(result,ensure_ascii=False,indent=2)); return 0
        if args.command=='error-add':
            result=add_candidate(args.ledger,read(args.entry)); print(json.dumps(result,ensure_ascii=False,indent=2)); return 0
        if args.command=='error-import-run':
            result=import_run(args.ledger,args.run); print(json.dumps({'added_error_ids':result},ensure_ascii=False,indent=2)); return 0
        if args.command=='error-confirm':
            result=confirm(args.ledger,args.error_id,args.reviewer,args.note,args.correction,args.source_evidence); print(json.dumps(result,ensure_ascii=False,indent=2)); return 0
        if args.command=='error-reject':
            result=reject(args.ledger,args.error_id,args.reviewer,args.note); print(json.dumps(result,ensure_ascii=False,indent=2)); return 0
        if args.command=='discover':
            result=discover(args.matrix,args.out,args.max_queries,args.max_sources); print(json.dumps(result,ensure_ascii=False,indent=2)); return 0 if not result['failed'] else 2
        (decide_group if args.group else decide)(args.run,args.id,args.action,args.reviewer,args.note,args.fingerprint); print('Review saved.'); return 0
    except Exception as e:
        print(type(e).__name__+': '+str(e),file=sys.stderr); return 2
if __name__=='__main__': sys.exit(main())
