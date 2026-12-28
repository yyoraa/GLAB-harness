"""Bounded remediation tools selected by Main, with immutable evidence gates."""
from urllib.parse import urlparse
from .core import PROMPTS, fetch, fetch_options, now, digest, review_checks

PROMPTS['coverage_auditor'] = '''You are the independent coverage-search mode of Auditor. You see no primary retrieval results. Actually search within the objective and explicit query_budget/source_limit. Return JSON {"queries":[strings],"sources":[{"url":"https://...","title":"...","relevance":"brief factual lead"}],"gaps":[strings]}. Seek original natural-lake bloom evidence in local languages, across all algal taxa and historical years. Exclude HAEDAT, reservoirs, rivers, artificial ponds and marine waters. Unknown natural origin remains an unverified lead. Never claim complete coverage or human verification. No long quotes.'''
PROMPTS['origin_retrieval'] = '''You are Retrieval in lake-origin lookup mode. Actually search for authoritative original evidence of the named lake's natural origin and identity, respecting query_budget and source_limit. Return JSON {"queries":[strings],"sources":[{"url":"https://...","title":"...","relevance":"why this may establish this particular lake's identity and origin"}],"gaps":[strings]}. Government or primary scientific sources preferred. A lake name or freshwater status is not proof of natural origin. Do not confuse namesakes or artificial reservoirs. Results are unverified URLs; another agent will inspect fetched text. No HAEDAT. No long quotes.'''
PROMPTS['origin_checker'] = '''You are Checker in lake-identity/origin mode. Compare the event lake record and original event text with the independently fetched origin text. Return JSON {"verdict":"pass/rework/human","issues":[strings],"quote":"exact origin-source substring or null","identity_quote":"exact origin-source substring or null","event_identity_quote":"exact event-source substring or null"}. Pass only when explicit natural origin AND the same lake identity are supported by these sources. Mere substring/name equality, freshwater/large-lake status and a search snippet are insufficient. Reservoirs and artificial lakes do not pass. Never infer unknown countries from memory. Preserve unresolved namesakes as human. Do not quote more than necessary; no human-verification claims.'''

MAIN_AUTONOMY = '''
You own runtime remediation. Do not wait for an external assistant to repair gaps.
coverage_audit requests an independent search (without your source list); inspect_lead admits a previously rejected or independently discovered URL for ORIGINAL fetch/extract/check, never as truth. defer_lead records a reason to leave it unresolved. When original facts are ambiguous, preserve them as candidates rather than rewriting them.
revise_origin retries an unsuccessful origin lookup with a different original source and preserved failure history. find_origin asks Retrieval to find independent natural-origin/identity evidence for a candidate lake; verify_origin fetches those originals and asks Checker to compare both sources. An unsuccessful lookup remains unknown. Prefer resolving missing natural origin before finishing when tools/budget permit.
adapt_strategy changes ONLY this run's bounded advisory guidance: include strategy={"role":"retrieval/extractor/checker","guidance":"specific instruction addressing an observed failure","evidence":"observed error/gap motivating the change","error_ids":["optional confirmed lesson IDs"]}. It cannot change protocols, budgets, approval, code or persistent prompts. Later calls receive the advice and its version; outcome counts are logged, but no improvement is proven without a controlled comparison. Use feedback during the loop to adapt, then inspect subsequent outcomes. You may finish with explicit unresolved gaps; never claim all global events collected.
'''

class Autonomy:
    def init_autonomy(self):
        self.coverage_audits=[]; self.leads={}; self.origin_jobs={}; self.origin_registry=[]; self.strategies=[]
        for lead in self.manifest.get('leads',[]): self.add_lead(lead,'manifest_import')

    def add_lead(self,hit,provenance):
        u=urlparse(hit.get('url',''))
        if u.scheme not in ('http','https') or not u.hostname or u.username or u.password or 'haedat' in u.hostname.lower():
            raise ValueError('Invalid remediation URL')
        existing=next((x for x in self.leads.values() if x['url']==hit['url']),None)
        if existing:
            if provenance not in existing['provenance']: existing['provenance'].append(provenance)
            return
        lid=f'L{len(self.leads)+1:03d}'
        self.leads[lid]={**hit,'id':lid,'provenance':[provenance],'status':'pending'}

    def sync_leads(self):
        for tid,report in self.search_reports.items():
            for h in report.get('sources',[]): self.add_lead(h,'retrieval:'+tid)
        for tid,t in self.tasks.items():
            for old in t.get('history',[]):
                for h in (old.get('search_report') or {}).get('sources',[]): self.add_lead(h,'retrieval_history:'+tid)
        urls={s['spec'].get('url') for s in self.states.values()}
        for lead in self.leads.values():
            if lead['url'] in urls: lead['status']='admitted'

    def autonomy_actions(self):
        self.sync_leads(); result=[]
        def add(tool,key=None): result.append({'action_id':tool+(':'+key if key else ''),'tool':tool,**({'source_id':key} if key else {})})
        if self.config.get('autonomous_remediation',False):
            if len(self.coverage_audits)<self.config.get('max_coverage_audits',1): add('coverage_audit')
            for lid,l in self.leads.items():
                if l['status']=='pending':
                    if len(self.states)<self.config.get('max_sources',30): add('inspect_lead',lid)
                    add('defer_lead',lid)
            if len(self.strategies)<self.config.get('max_strategy_updates',2): add('adapt_strategy')
            for sid,s in self.states.items():
                if s['failed'] or s['stage'] not in ('resolved','needs_decision'): continue
                for i,r in enumerate(s['records']):
                    if not isinstance(r,dict) or r.get('kind')!='bloom_event' or r.get('waterbody_type') not in ('lake','unknown'): continue
                    key=f'{sid}_{i}'
                    # One lookup per lake per source, retaining explicit record identity.
                    if any(j['source_id']==sid and j['record'].get('lake')==r.get('lake') for j in self.origin_jobs.values()): continue
                    if len(self.origin_jobs)<self.config.get('max_origin_lookups',3): add('find_origin',key)
            for key,j in self.origin_jobs.items():
                if j['status']=='searched': add('verify_origin',key)
                elif j['status'] in ('unresolved','attempted') and j.get('revision',0)<self.config.get('max_origin_revisions',1): add('revise_origin',key)
        return result

    def autonomy_payload(self):
        return {'coverage_audits':self.coverage_audits,'remediation_leads':self.leads,
                'origin_jobs':self.origin_jobs,'origin_registry':self.origin_registry,'run_strategy_versions':self.strategies}

    def guidance(self,role):
        return self.skill_guidance(role)+[s for s in self.strategies if s['role']==role][-1:]

    def checked_search(self,result,queries,limit):
        if not isinstance(result.get('queries'),list) or len(result['queries'])>queries or not all(isinstance(q,str) for q in result['queries']): raise ValueError('Remediation query budget violation')
        if not isinstance(result.get('sources'),list) or len(result['sources'])>limit or not isinstance(result.get('gaps'),list): raise ValueError('Malformed remediation search')
        for h in result['sources']:
            u=urlparse(h.get('url',''))
            if u.scheme not in ('http','https') or not u.hostname or u.username or u.password or 'haedat' in u.hostname.lower(): raise ValueError('Invalid remediation URL')
        return result

    def dispatch_autonomy(self,tool,key,choice):
        if tool=='coverage_audit':
            n=len(self.coverage_audits)+1; q=self.config.get('coverage_query_budget',2); limit=self.config.get('coverage_source_limit',2)
            report={'status':'attempted','time':now()}; self.coverage_audits.append(report)
            result=self.model.call('coverage_auditor',{'objective':self.manifest.get('collection_scope','Search original documentary evidence of algal blooms in natural lakes, all algal taxa and historical years; exclude HAEDAT, reservoirs, artificial ponds, rivers and marine waters.'),'regions':self.allowed_regions,'query_budget':q,'source_limit':limit},str(n))
            report.update(self.checked_search(result,q,limit),status='unverified_leads')
            for h in result['sources']: self.add_lead(h,'independent_audit:'+str(n))
        elif tool=='inspect_lead':
            lead=self.leads[key]; sid=f'M{len(self.states)+1:03d}'
            while sid in self.states: sid='M'+str(int(sid[1:])+1).zfill(3)
            self.states[sid]={'spec':{**lead,'id':sid,'recovery_provenance':lead['provenance']},'stage':'pending','records':[],'version':0,'reworks':0,'check':None,'hard_errors':[],'audit_done':False,'audit_required_sample':True,'escalated':False,'failed':False}
            lead.update(status='admitted',source_id=sid); self.linking='pending'
        elif tool=='defer_lead': self.leads[key].update(status='deferred',reason=choice['reason'])
        elif tool=='adapt_strategy':
            s=choice.get('strategy',{})
            if not {'role','guidance','evidence'}<=set(s) or not set(s)<={'role','guidance','evidence','error_ids'} or s.get('role') not in ('retrieval','extractor','checker'): raise ValueError('Strategy must contain role/guidance/evidence and optional error_ids')
            if any(not isinstance(s.get(k),str) or not 1<=len(s[k])<=1200 for k in ('guidance','evidence')): raise ValueError('Strategy requires bounded guidance and evidence')
            ids=s.get('error_ids',[])
            if not isinstance(ids,list) or len(ids)>5 or len(set(ids))!=len(ids) or any(not isinstance(v,str) or v not in {e['error_id'] for e in self.error_lessons} for v in ids): raise ValueError('Unknown or duplicate confirmed error_id')
            s['error_ids']=ids
            self.strategies.append({**s,'version':len(self.strategies)+1,'time':now(),'scope':'run_only_advice','performance_improvement':'not_evaluated','baseline':{'calls':self.model.calls,'errors':len(self.errors),'candidates':len(self.candidates())}})
        elif tool in ('find_origin','revise_origin'):
            previous=self.origin_jobs.get(key)
            sid,index=key.rsplit('_',1); record=self.states[sid]['records'][int(index)]
            job={'source_id':sid,'record':record,'status':'attempted','revision':previous.get('revision',0)+1 if previous else 0,'history':previous.get('history',[])+[{k:v for k,v in previous.items() if k!='history'}] if previous else []}; self.origin_jobs[key]=job
            q=self.config.get('origin_query_budget',2)
            result=self.model.call('origin_retrieval',{'run_guidance':self.guidance('retrieval'),'lake_record':record,'event_source':{k:v for k,v in self.sources[sid].items() if k!='text'},'query_budget':q,'source_limit':1,'previous_attempt':previous,'failure_feedback':[e for e in self.errors if e.get('source_id')==key]},key+(f':revision:{job["revision"]}' if job['revision'] else ''))
            job.update(report=self.checked_search(result,q,1),status='searched' if result['sources'] else 'unresolved')
        elif tool=='verify_origin':
            job=self.origin_jobs[key]; job['status']='unresolved'; sid=job['source_id']; event=self.sources[sid]
            hit=job['report']['sources'][0]; oid='O_'+key
            source=fetch({**hit,'id':oid},self.manifest_path.parent,self.root,**fetch_options(self.config))
            if len(source['text'])>self.config.get('max_source_chars',40000): raise ValueError('Origin source too long')
            if event.get('document_chunks'): raise ValueError('Segmented event source requires cross-chunk identity review')
            check=self.model.call('origin_checker',{'lake_record':job['record'],'event_source':event['text'],'origin_source':source['text']},key)
            job['check']=check
            if not review_checks(check): raise ValueError('Malformed origin check')
            if check['verdict']=='pass':
                for field,text in [('quote',source['text']),('identity_quote',source['text']),('event_identity_quote',event['text'])]:
                    if not isinstance(check.get(field),str) or not check[field].strip() or check[field] not in text: raise ValueError('Origin check quote unsupported: '+field)
                entry={'id':oid,'lake_id':'local:'+digest({'lake':job['record']['lake'],'country':job['record'].get('country'),'source':sid})[:16],'aliases':[job['record']['lake']],'country':job['record'].get('country'),'country_aliases':[job['record'].get('country')],'event_hosts':[urlparse(event.get('url','')).hostname],'event_source_ids':[sid], 'url':hit['url'],'source_sha256':source['text_sha256'],'quote':check['quote'],'identity_quote':check['identity_quote'],'event_identity_quote':check['event_identity_quote'],'fetched_at':source['fetched_at'],'status':'source_checked_by_agents_not_human','human_verified':False}
                self.origin_registry.append(entry);job['status']='supported_candidate'
                for error in self.errors:
                    if error.get('source_id')==key and error.get('stage') in ('find_origin','revise_origin','verify_origin'):error['resolved_by_revision']='origin:'+str(job.get('revision',0))
        else: return False
        return True
