"""Export scope-separated collection tables; never infer human verification."""
import csv,json
from urllib.parse import urlparse
from pathlib import Path
from .core import read,write

FIELDS=['事件编号','湖泊名称','国家地区','发生时间及精度','具体湖区','水华类型或藻类','事件简述','原文指标及单位','来源标题','发布日期','来源链接','短摘录','证据位置','待核实问题','核验状态','归并状态','分类原因']

def classify(c, origin=None):
    r=c['record']; natural=r.get('natural_lake',{}).get('status','unknown')
    if r.get('waterbody_type') in ('reservoir','pond','river') or natural=='excluded': return 'excluded','非自然湖泊或明确排除水体'
    if c.get('document_coverage',{}).get('cross_chunk_review_required'): return 'leads','长文已分段读取，跨段上下文尚待核对'
    if c.get('validation_errors'): return 'leads','字段或原文证据校验失败'
    if r.get('kind') in ('annual_summary','monitoring_observation'): return 'monitoring','监测或年度汇总；不是独立完整事件'
    if r.get('kind')!='bloom_event': return 'leads','非明确水华事件；分类群未水华不能充当整湖阴性'
    origin_quote=str(r.get('natural_lake',{}).get('quote') or '').lower()
    origin_terms=('natural','naturel','natür','tectonic','tektonik','tectón','glacial','volcanic','crater','oxbow','maar','天然','自然湖','构造','構造','断层','斷層','火山','冰川','カルデラ','火口','естествен','природн','doğal','طبيعي','प्राकृतिक','ธรรมชาติ')
    if origin is None and (natural!='supported' or not any(term in origin_quote for term in origin_terms)): return 'leads','自然湖泊属性缺少明确成因/天然属性表述，待补证（保守文字门槛，不是人工确认）'
    return 'events','有水华及自然湖泊证据的候选，待人工核验'

def match_origin(record, source, registry):
    for entry in registry:
        if (entry.get('status') in ('source_checked_by_assistant_not_human','source_checked_by_agents_not_human') and entry.get('source_sha256') and entry.get('quote') and (not entry.get('event_source_ids') or source.get('id') in entry['event_source_ids']) and record.get('lake') in entry.get('aliases',[]) and urlparse(source.get('url','')).hostname in entry.get('event_hosts',[]) and record.get('country') in [None]+entry.get('country_aliases',[entry.get('country')])):
            return entry
    return None

def collect(run_path,out,registry=None):
    root=Path(run_path);target=Path(out);target.mkdir(parents=True,exist_ok=True); registry=list(registry or []) + (read(root/'lake-origin-registry.json') if (root/'lake-origin-registry.json').exists() else [])
    sources={s['id']:s for s in read(root/'sources.json')};tables={k:[] for k in ('events','monitoring','leads','excluded')}
    prefix=root.name; quoted_sources=set()
    for c in read(root/'candidates.json'):
        r=c['record'];src=sources.get(c['source_id'],{});origin=match_origin(r,src,registry);table,reason=classify(c,origin)
        textpath=root/'sources'/(c['source_id']+'.txt');text=textpath.read_text() if textpath.exists() else ''
        quote=r.get('evidence',{}).get('description','');start=text.find(quote) if quote else -1
        # These positions refer to the preserved normalized original text, not fabricated page numbers.
        location=f"{c['source_id']}.txt 字符{start}起" if start>=0 else '未知'
        occ=[{k:v for k,v in d.items() if k!='quote'} for d in r.get('dates',[]) if d.get('role')=='occurrence']
        pubs=[d['value'] for d in r.get('dates',[]) if d.get('role')=='publication']
        uncertainty=list(r.get('uncertainties',[]))+c.get('validation_errors',[])+c.get('checker',{}).get('issues',[])
        if origin: uncertainty.append('天然属性由独立湖泊来源补证：'+origin['url']+'；湖泊ID='+origin['lake_id']+'；仍待人工核验，原始事件字段不改写')
        if c.get('status')=='needs_review':uncertainty.append('存在模型审计/核对分歧，需对照原文')
        if not occ:uncertainty.append('没有可标准化的明确发生日期；不使用发表日代替')
        excerpt=(quote[:60]+'…') if c['source_id'] not in quoted_sources and len(quote)>60 else (quote if c['source_id'] not in quoted_sources else '同一来源摘录见该来源首行；完整证据保存在本地原文快照')
        quoted_sources.add(c['source_id'])
        values=[prefix+'-'+c['id'],r.get('lake'),r.get('country'),json.dumps(occ,ensure_ascii=False) if occ else None,r.get('lake_area',{}).get('value'),r.get('bloom_taxa',{}).get('value'),r.get('description'),json.dumps([m.get('value') for m in r.get('measurements',[])],ensure_ascii=False),src.get('title'),'; '.join(pubs),src.get('url'),excerpt,location,'; '.join(uncertainty),'候选，待人工核验','待跨来源/历史批次归并',reason]
        tables[table].append(dict(zip(FIELDS,[v if v not in (None,'') else '未知' for v in values])))
    coverage=read(root/'coverage.json')
    fetched=set(sources)
    represented={c['source_id'] for c in read(root/'candidates.json')}
    for sid,src in sources.items():
        if sid not in represented:
            row={k:'未知' for k in FIELDS};row.update(事件编号=prefix+'-'+sid,来源标题=src.get('title','未知'),来源链接=src.get('url','未知'),核验状态='已读取原文但无候选记录',分类原因='空抽取或抽取未完成；不代表没有水华，保留待核查');tables['leads'].append(row)
    for src in coverage.get('discovered_sources',[]):
        if src['id'] not in fetched:
            row={k:'未知' for k in FIELDS};row.update(事件编号=prefix+'-'+src['id'],来源标题=src.get('title','未知'),来源链接=src.get('url','未知'),核验状态='未读取原文线索',分类原因='原文未成功获取或未完成处理');tables['leads'].append(row)
    # Preserve rejected retrieval hits as leads, not silently dropped sources.
    known_urls={r['来源链接'] for rows in tables.values() for r in rows}
    reports=list(coverage.get('search_reports',{}).values())
    if (root/'autonomy.json').exists():
        autonomy=read(root/'autonomy.json');reports += autonomy.get('coverage_audits',[])
        reports.append({'sources':list(autonomy.get('remediation_leads',{}).values())})
    for task in coverage.get('tasks',{}).values():
        reports += [h.get('search_report',{}) or {} for h in task.get('history',[])]
    for report in reports:
        for hit in report.get('sources',[]):
            if hit.get('url') in known_urls: continue
            known_urls.add(hit.get('url'))
            row={k:'未知' for k in FIELDS};row.update(事件编号=prefix+'-lead-'+str(len(tables['leads'])+1),来源标题=hit.get('title','未知'),来源链接=hit.get('url','未知'),核验状态='检索线索，未完成原文抽取',分类原因='检索检查未接纳或原文尚未处理；保留待补证',待核实问题=hit.get('relevance','未知'));tables['leads'].append(row)
    for name,rows in tables.items():
        with (target/(name+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.DictWriter(f,fieldnames=FIELDS);w.writeheader()
            for row in rows:
                w.writerow({k:("'"+v if isinstance(v,str) and v.startswith(('=','+','-','@')) else v) for k,v in row.items()})
    progress=[]
    for task in coverage['tasks'].values():
        progress.append({'region':task['region'],'language':task['language'],'source_type':task['source_type'],'objective':task['objective'],'status':task['status'],'revision':task.get('revision',0),'queries':coverage['search_reports'].get(task['task_id'],{}).get('queries',[]),'gaps':coverage['search_reports'].get(task['task_id'],{}).get('gaps',[])})
    summary={'tables':{k:len(v) for k,v in tables.items()},'globally_complete':False,'human_verified':0,'run':read(root/'run.json'),'progress':progress,'remaining':'Country/language/historical coverage remains incomplete; no global completeness claim. Prior Batch12 workbook preserved separately; no unsupported cross-batch merging.'}
    write(target/'collection-summary.json',summary);write(target/'tables.json',tables)
    return summary
