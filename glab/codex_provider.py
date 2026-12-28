"""Run one isolated role via an existing Codex login; retain only public output."""
import json, subprocess, tempfile
from pathlib import Path

def invoke(config, prompt, payload, role):
    model=config.get('role_models',{}).get(role,config['model'])
    effort=config.get('reasoning_effort','medium')
    with tempfile.TemporaryDirectory(prefix='glab-role-') as cwd:
        cmd=['codex','exec','--ephemeral','--ignore-user-config','--skip-git-repo-check','--cd',cwd,
             '-s','read-only','-m',model,'-c',f'model_reasoning_effort={json.dumps(effort)}',
             '-c','web_search="live"' if role in ('retrieval','literature_scout','coverage_auditor','origin_retrieval') else 'web_search="disabled"',
             '--disable','shell_tool','--disable','multi_agent','--disable','apps',
             '--disable','hooks','--disable','remote_plugin','--disable','memories','--json','-']
        content=prompt+'\nDo not use shell, filesystem, apps, delegation or messaging tools. '+(
            'Use web search to execute the task. Keep queries within the supplied budget. ' if role in ('retrieval','literature_scout','coverage_auditor','origin_retrieval') else 'Do not use tools. ')
        content+='Return ONLY the requested JSON object, without Markdown.\nINPUT:\n'+json.dumps(payload,ensure_ascii=False)
        try: p=subprocess.run(cmd,input=content,text=True,capture_output=True,timeout=config.get('timeout',180))
        except subprocess.TimeoutExpired: raise RuntimeError('Codex role call timed out') from None
    answer=None; usage={}; searches=[]; forbidden=[]
    for line in p.stdout.splitlines():
        try: event=json.loads(line)
        except ValueError: continue
        item=event.get('item',{}); kind=item.get('type')
        if event.get('type')=='item.completed' and kind=='agent_message': answer=item.get('text')
        if event.get('type')=='turn.completed': usage=event.get('usage',{})
        if event.get('type')=='item.completed' and kind in ('web_search','web_search_call'):
            # Web query/action metadata is public; reasoning events are never saved.
            searches.append({k:item[k] for k in ('type','query','action','status','url','queries') if k in item})
        if event.get('type')=='item.completed' and kind in ('command_execution','mcp_tool_call','file_change'):
            forbidden.append(kind)
    if p.returncode or not answer: raise RuntimeError(f'Codex role failed (exit {p.returncode}); no valid final output')
    if forbidden: raise RuntimeError('Role attempted disallowed tool type')
    if answer.startswith('```'):
        answer=answer.split('\n',1)[1].rsplit('```',1)[0].strip()
    result=json.loads(answer)
    return result,usage,{'requested_model':model,'reasoning_effort':effort,'web_actions':searches}
