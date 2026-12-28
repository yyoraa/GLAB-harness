"""Main-selected source workflows and compact state with lossless drill-down."""
from concurrent.futures import ThreadPoolExecutor
from .core import log,write,now

FAST_PROMPT='''
When process_sources is offered, prefer dispatching a complete workflow for up to max_parallel_sources eligible sources together. This action REQUIRES a top-level source_ids array in addition to action_id and reason. Complete JSON example (replace IDs with actual eligible_source_ids): {"action_id":"process_sources","source_ids":["S1","S2","S3"],"reason":"Process these three independent sources"}. Returning only action_id and reason is INVALID. Never omit source_ids. For normal processing, use the configured batch capacity when enough independent sources are eligible; do not hard-code a three-source limit. Independent sources run concurrently; each source retains fetch -> extract -> check -> required audit ordering. The worker stops on any failure or disagreement and returns it to YOU; it never chooses rework, escalation, origin evidence or approval. Use individual actions for targeted intervention if needed.
When rework_sources is offered, YOU may explicitly approve one bounded rework for each of up to max_parallel_sources eligible sources in one decision, if their feedback calls for repair. Full JSON: {"action_id":"rework_sources","source_ids":["S1","S2"],"reason":"Approve one feedback-guided rework for these sources"}. Each worker performs exactly one rework then check and required audit, and stops on renewed disagreement. No worker may start a second rework. Prefer this batch to serial rework actions when multiple sources need independent repairs; escalate unrepairable ambiguity separately. Never select a source merely to fill a batch.
When state_format=compact, you see concise summaries, not missing evidence. Original documents remain fully available to extraction/checking/auditing. If a summary is insufficient to decide, choose inspect_state with section and optional item_id from detail_sections; the next decision sees the full selected stored data. Do not assume an omitted quote or history is absent. This tool cannot read arbitrary files. Use existing loaded skills; workflow calls inherit the active skill and run guidance.
'''

class Throughput:
    def init_throughput(self):
        self.detail_view=None;self.workflow_runs=[]
        n=self.config.get('max_parallel_sources',3)
        if type(n)!=int or not 1<=n<=6:raise ValueError('max_parallel_sources must be between 1 and 6')

    def eligible_sources(self):
        return [sid for sid,s in self.states.items() if not s['failed'] and (s['stage'] in ('pending','fetched','extracted') or (s['stage']=='resolved' and not s['audit_done'] and self.required_audit(s)))]

    def rework_eligible_sources(self):
        return [sid for sid,s in self.states.items() if not s['failed'] and s['stage']=='needs_decision' and s['reworks']<self.config.get('max_reworks',1)]

    def throughput_actions(self):
        actions=[]
        if self.config.get('source_workflows',False) and self.eligible_sources():actions.append({'action_id':'process_sources','tool':'process_sources','required_arguments':{'source_ids':{'type':'array','items':'exact eligible source IDs','min_items':1,'max_items':self.config.get('max_parallel_sources',3),'eligible_values':self.eligible_sources()}}})
        if self.config.get('parallel_reworks',False) and self.rework_eligible_sources():actions.append({'action_id':'rework_sources','tool':'rework_sources','required_arguments':{'source_ids':{'type':'array','min_items':1,'max_items':self.config.get('max_parallel_sources',3),'eligible_values':self.rework_eligible_sources()}}})
        if self.config.get('compact_main',False):actions.append({'action_id':'inspect_state','tool':'inspect_state','required_arguments':{'section':self.detail_sections()},'optional_arguments':['item_id']})
        return actions

    def run_source_workflow(self,sid,rework=False):
        start=now();steps=[]
        if rework:
            action={'action_id':'rework:'+sid,'tool':'rework','source_id':sid}
            self.dispatch({'action_id':action['action_id'],'reason':'Execute one rework explicitly approved by Main'},[action],record_decision=False)
            steps.append('rework')
        for _ in range(4):
            s=self.states[sid]
            if s['failed']:break
            tool={'pending':'fetch','fetched':'extract','extracted':'check'}.get(s['stage'])
            if s['stage']=='resolved' and not s['audit_done'] and self.required_audit(s):tool='audit'
            if not tool:break
            action={'action_id':tool+':'+sid,'tool':tool,'source_id':sid}
            self.dispatch({'action_id':action['action_id'],'reason':'Execute the Main-selected source workflow'},[action],record_decision=False)
            steps.append(tool)
        return {'source_id':sid,'started_at':start,'finished_at':now(),'steps':steps,'stage':self.states[sid]['stage'],'failed':self.states[sid]['failed']}

    def dispatch_throughput(self,tool,choice):
        if tool in ('process_sources','rework_sources'):
            ids=choice.get('source_ids');eligible=self.rework_eligible_sources() if tool=='rework_sources' else self.eligible_sources()
            if ids is None:raise ValueError('Missing required top-level source_ids array. Return action_id, source_ids=[exact eligible IDs], and reason together.')
            if not isinstance(ids,list) or not 1<=len(ids)<=self.config.get('max_parallel_sources',3) or any(not isinstance(s,str) or s not in eligible for s in ids) or len(set(ids))!=len(ids):raise ValueError('Workflow requires unique eligible source IDs within concurrency limit')
            with ThreadPoolExecutor(max_workers=len(ids)) as pool:
                # Join every worker before Main reads state, persists, or mutates skills.
                results=list(pool.map(lambda sid:self.run_source_workflow(sid,rework=tool=='rework_sources'),ids))
            self.workflow_runs.append({'time':now(),'tool':tool,'source_ids':ids,'results':results})
            write(self.root/'workflows.json',self.workflow_runs)
        elif tool=='inspect_state':
            full=self.full_state_payload([]);section=choice.get('section');item=choice.get('item_id')
            if section not in self.detail_sections():raise ValueError('Unknown state section')
            value=full[section]
            if item is not None:
                if not isinstance(item,str):raise ValueError('Invalid state item ID')
                if isinstance(value,dict):
                    if item not in value:raise ValueError('Unknown state item')
                    value=value[item]
                elif isinstance(value,list):
                    found=[v for v in value if isinstance(v,dict) and item in (v.get('source_id'),v.get('id'),v.get('task_id'))]
                    if not found:raise ValueError('Unknown state item')
                    value=found
                else:raise ValueError('Section does not have items')
            self.detail_view={'section':section,'item_id':item,'data':value}
        else:return False
        return True

    @staticmethod
    def detail_sections():
        return ['sources','retrieval_tasks','search_reports','search_checks','audit_findings','errors','origin_jobs','origin_registry','remediation_leads','skill_catalog','literature_scout_report','run_strategy_versions','groups']

    @staticmethod
    def record_summary(record):
        if not isinstance(record,dict):return {'invalid_record':True}
        natural=record.get('natural_lake');dates=record.get('dates');uncertainties=record.get('uncertainties')
        return {'lake':record.get('lake'),'country':record.get('country'),'kind':record.get('kind'),
                'natural_lake_status':natural.get('status') if isinstance(natural,dict) else None,
                'dates':[{k:v for k,v in d.items() if k!='quote'} if isinstance(d,dict) else {'invalid_date':True} for d in dates] if isinstance(dates,list) else {'invalid_dates':True},
                'description':str(record.get('description',''))[:240],
                'uncertainties':uncertainties[:3] if isinstance(uncertainties,list) else {'invalid_uncertainties':True}}

    def state_payload(self,actions):
        full=self.full_state_payload(actions)
        full['workflow_options']={'eligible_source_ids':self.eligible_sources(),'rework_eligible_source_ids':self.rework_eligible_sources(),'max_parallel_sources':self.config.get('max_parallel_sources',3)}
        if not self.config.get('compact_main',False):return full
        write(self.root/'main_state_full.json',full)
        compact=dict(full)
        compact['state_format']='compact';compact['detail_sections']=self.detail_sections();compact['requested_detail']=self.detail_view
        compact['sources']=[]
        for s in full['sources']:
            v={k:x for k,x in s.items() if k!='records'}
            v['records']=[self.record_summary(r) for r in s['records']]
            compact['sources'].append(v)
        compact['retrieval_tasks']={k:{f:v for f,v in t.items() if f!='history'} for k,t in self.tasks.items()}
        compact['search_reports']={k:{'queries':r.get('queries'),'sources':[{'url':h.get('url'),'title':h.get('title')} for h in r.get('sources',[])],'gaps':r.get('gaps')} for k,r in self.search_reports.items()}
        compact['audit_findings']=[{k:v for k,v in a.items() if k!='records'}|{'record_count':len(a.get('records',[]))} for a in self.audit]
        compact['skill_catalog']={k:{'purpose':v['definition']['purpose'],'trigger':v['definition']['trigger'],'steps':v['definition']['steps'],'status':v['status']} for k,v in self.skills.items()}
        compact['skill_events']=self.skill_events[-3:]
        compact['remediation_leads']={k:{f:v for f,v in l.items() if f in ('id','url','title','status','reason','provenance')} for k,l in self.leads.items()}
        compact['origin_jobs']={k:{'source_id':j['source_id'],'lake':j['record'].get('lake'),'status':j['status'],'revision':j.get('revision',0),'check':j.get('check',{}).get('verdict'),'issues':j.get('check',{}).get('issues',[]),'gaps':j.get('report',{}).get('gaps',[])} for k,j in self.origin_jobs.items()}
        compact['origin_registry']=[{k:v for k,v in r.items() if k not in ('quote','identity_quote','event_identity_quote')} for r in self.origin_registry]
        compact['coverage_audits']=[{'status':r['status'],'source_count':len(r.get('sources',[])),'gaps':r.get('gaps',[])} for r in self.coverage_audits]
        return compact
