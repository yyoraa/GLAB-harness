"""Main's persistent procedural skill library; recipes never grant new tools."""
import re
from pathlib import Path
from .core import read,write,now,digest

TOOLS={'rework_sources','process_sources','inspect_state','create_task','revise_task','retrieve','check_retrieval','fetch','extract','check','rework','escalate','audit','link','check_links','coverage_audit','inspect_lead','defer_lead','find_origin','revise_origin','verify_origin','adapt_strategy'}
FIELDS={'name','purpose','trigger','steps','guidance','evidence'}
BUILTINS=[
 {'name':'recover-source-leads','purpose':'Recover useful rejected search URLs without promoting them to event truth.','trigger':'Retrieval rejected useful partial results or earlier sources remain unprocessed.','steps':['inspect_lead','fetch','extract','check','audit'],'guidance':{'checker':'For retrieval, partial geographic coverage is a gap, not grounds to reject every useful URL. At extraction, require original evidence for all event fields.'},'evidence':'Earlier broad search rejected useful partial-coverage leads.'},
 {'name':'verify-natural-lake','purpose':'Find and check independent evidence that the event concerns the same natural lake.','trigger':'A bloom candidate lacks explicit natural-origin evidence.','steps':['find_origin','revise_origin','verify_origin'],'guidance':{'extractor':'A lake name, freshwater status or lake size is not proof of natural origin. Preserve unknown status until original evidence supports it.'},'evidence':'Earlier extraction inferred natural origin from freshwater/lake wording.'},
 {'name':'independent-coverage-search','purpose':'Search independently for missed documentary leads.','trigger':'A bounded batch has geographic/language gaps or few useful sources.','steps':['coverage_audit','inspect_lead','fetch','extract','check'],'guidance':{'retrieval':'Use local-language original sources; distinguish no result from inability to access or inspect a source.'},'evidence':'A second independent search found additional sources in earlier batches.'}
]
SKILL_PROMPT='''
You have a procedural skill library in skill_catalog. A skill is a reusable workflow and role advice, not a new agent or permission. use_skill:<name> activates its recipe/advice; you still choose each actual tool action according to current state and checks. add_skill lets YOU create and persist a new reusable skill when an observed problem is not adequately covered. Include skill={"name":"lowercase-hyphen-slug","purpose":"...","trigger":"when to apply","steps":[existing tool names],"guidance":{"retrieval/extractor/checker":"bounded advice"},"evidence":"actual observed failure or feedback"}. Use one or more valid guidance keys. Avoid duplicating existing skills. After adding a relevant skill, invoke it and inspect subsequent outcomes. Added skills are immediately usable candidate procedures, not empirically proven improvements. They are saved for later runs when a skill_library is configured. You cannot add shell commands, arbitrary code, new tool permissions, change human-verification rules or raise budgets through a skill. Fixed source protocols override every skill. Record useful general lessons rather than unsupported facts about a particular lake.
'''

def validate_skill(s):
    if not isinstance(s,dict) or set(s)!=FIELDS: raise ValueError('Skill requires exactly name/purpose/trigger/steps/guidance/evidence')
    if not isinstance(s['name'],str) or not re.fullmatch(r'[a-z][a-z0-9-]{2,63}',s['name']): raise ValueError('Invalid skill name')
    for f in ('purpose','trigger','evidence'):
        if not isinstance(s[f],str) or not 1<=len(s[f])<=1200: raise ValueError('Invalid skill '+f)
    if not isinstance(s['steps'],list) or not 1<=len(s['steps'])<=12 or any(not isinstance(x,str) or x not in TOOLS for x in s['steps']): raise ValueError('Skill can only reference existing tools')
    g=s['guidance']
    if not isinstance(g,dict) or not g or not set(g)<= {'retrieval','extractor','checker'} or any(not isinstance(v,str) or not 1<=len(v)<=1200 for v in g.values()): raise ValueError('Invalid skill role guidance')
    return s

class Skills:
    def init_skills(self):
        self.skills={s['name']:{'definition':s,'origin':'builtin','status':'procedure_not_effectiveness_claim'} for s in BUILTINS}
        self.skill_events=[];self.active_skill=None;self.added_skills=0
        directory=self.config.get('skill_library')
        self.skill_library=Path(directory).resolve() if directory else None
        if self.skill_library:
            paths=sorted(self.skill_library.glob('*/skill.json'))
            if len(paths)>100: raise ValueError('Skill library exceeds 100 entries')
            for path in paths:
                if path.stat().st_size>20000: raise ValueError('Skill file exceeds size limit')
                obj=read(path);definition=validate_skill(obj['definition']);name=definition['name']
                if name in self.skills: raise ValueError('Skill library cannot overwrite builtin skill')
                if obj.get('definition_hash')!=digest(definition): raise ValueError('Skill hash mismatch')
                self.skills[name]={'definition':definition,'origin':'persisted_main','status':'candidate_unvalidated','definition_hash':digest(definition)}

    def skill_actions(self):
        if not self.config.get('autonomous_remediation',False):return []
        actions=[{'action_id':'use_skill:'+name,'tool':'use_skill','source_id':name} for name in self.skills if name!=self.active_skill]
        if self.added_skills<self.config.get('max_new_skills',2):actions.append({'action_id':'add_skill','tool':'add_skill'})
        return actions

    def skill_payload(self):
        return {'skill_catalog':self.skills,'active_skill':self.active_skill,'skill_events':self.skill_events}

    def skill_guidance(self,role):
        if not self.active_skill:return []
        s=self.skills[self.active_skill]
        advice=s['definition']['guidance'].get(role)
        return [{'skill':self.active_skill,'guidance':advice,'status':s['status'],'scope':'advice_subordinate_to_fixed_protocol'}] if advice else []

    def dispatch_skill(self,tool,key,choice):
        if tool=='add_skill':
            s=validate_skill(choice.get('skill'));name=s['name']
            if name in self.skills: raise ValueError('Existing skill name cannot be overwritten')
            entry={'definition':s,'origin':'main_created','status':'candidate_unvalidated','definition_hash':digest(s),'created_at':now()}
            if self.skill_library:
                target=self.skill_library/name
                target.mkdir(parents=True,exist_ok=False)
                write(target/'skill.json',entry)
                self.write_skill_md(target,s)
            self.skills[name]=entry;self.added_skills+=1
            self.skill_events.append({'event':'added','name':name,'time':now(),'reason':choice['reason'],'persisted':bool(self.skill_library),'status':'candidate_unvalidated'})
        elif tool=='use_skill':
            self.active_skill=key
            self.skill_events.append({'event':'activated','name':key,'time':now(),'reason':choice['reason'],'calls_before':self.model.calls,'errors_before':len(self.errors),'candidates_before':len(self.candidates())})
        else:return False
        return True

    @staticmethod
    def write_skill_md(target,s):
        text=f"# {s['name']}\n\n{s['purpose']}\n\n## When to use\n\n{s['trigger']}\n\n## Procedure\n\n"+'\n'.join(f'{i}. {x}' for i,x in enumerate(s['steps'],1))+'\n\n## Role guidance\n\n'+'\n'.join(f'- {r}: {v}' for r,v in s['guidance'].items())+f"\n\n## Origin\n\n{s['evidence']}\n\nCandidate procedure; effectiveness unvalidated. Original-evidence, budget, and human-review gates remain fixed. No executable code or new permissions.\n"
        (target/'SKILL.md').write_text(text,encoding='utf-8')

    def persist_skills(self):
        write(self.root/'skills.json',self.skill_payload())
        for name,obj in self.skills.items():
            target=self.root/'skills'/name;target.mkdir(parents=True,exist_ok=True)
            write(target/'skill.json',obj);self.write_skill_md(target,obj['definition'])
        outcomes=[]
        for event in self.skill_events:
            if event['event']=='activated':outcomes.append({**event,'current_calls':self.model.calls,'current_errors':len(self.errors),'current_candidates':len(self.candidates()),'comparison':'descriptive_only_not_causal_evaluation'})
        write(self.root/'skill_outcomes.json',outcomes)
