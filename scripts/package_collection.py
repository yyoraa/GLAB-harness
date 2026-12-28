"""Build a new cumulative workbook, preserving legacy sheets without revalidating them."""
import argparse,json,sys,re
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from glab.collection_export import collect,FIELDS
from openpyxl import load_workbook
from openpyxl.styles import Font,PatternFill
p=argparse.ArgumentParser();p.add_argument('--run',required=True);p.add_argument('--baseline',required=True);p.add_argument('--out',required=True);p.add_argument('--registry');p.add_argument('--phase');a=p.parse_args()
out=Path(a.out);summary=collect(a.run,out,json.loads(Path(a.registry).read_text()) if a.registry else None);tables=json.loads((out/'tables.json').read_text())
phase='自主' if 'main-autonomous' in a.run or 'main-skills' in a.run else '广域' if 'global-first' in a.run else '补漏' if 'audit-followup' in a.run else '回收'
if a.phase:
 if not re.fullmatch(r'[A-Za-z0-9_\u4e00-\u9fff-]{1,12}',a.phase):raise ValueError('Invalid sheet phase')
 phase=a.phase
w=load_workbook(a.baseline);prior={s.title:s.max_row-1 for s in w};old_urls=set()
for s in w:
 rows=s.iter_rows(values_only=True);headers=next(rows,[]);cols=[i for i,h in enumerate(headers) if h and ('链接' in str(h) or str(h)=='来源')]
 for row in rows:
  for i in cols:
   if i<len(row) and isinstance(row[i],str) and row[i].startswith('http'):old_urls.add(row[i].strip().rstrip('/'))
for k,name in [('events','新批_事件候选'),('monitoring','新批_监测汇总'),('leads','新批_待核线索'),('excluded','新批_排除')]:
 s=w.create_sheet(name.replace('新批',phase));s.append(FIELDS+['历史批次同URL'])
 for row in tables[k]:
  values=[re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]','',row[f]) if isinstance(row[f],str) else row[f] for f in FIELDS];values=["'"+v if isinstance(v,str) and v.startswith(('=','+','-','@')) else v for v in values]
  s.append(values+['是，需进一步比对事件' if row['来源链接'].strip().rstrip('/') in old_urls else '未找到相同URL；不代表新事件'])
 s.freeze_panes='A2';s.auto_filter.ref=s.dimensions
 for c in s[1]:c.font=Font(bold=True,color='FFFFFF');c.fill=PatternFill('solid',fgColor='1F4E79')
 for col in s.columns:s.column_dimensions[col[0].column_letter].width=28
s=w.create_sheet(phase+'_检索进度');s.append(['地区','语言','来源类型','任务目标','状态','修订数','查询','缺口'])
for t in summary['progress']:s.append([t.get(k) if not isinstance(t.get(k),list) else '\n'.join(t[k]) for k in ('region','language','source_type','objective','status','revision','queries','gaps')])
s=w.create_sheet(phase+'_运行说明');s.append(['项目','内容'])
for k,v in {'旧表保留':'原Batch12全部工作表原样保留，不等于重新核验','旧表行数':json.dumps(prior,ensure_ascii=False),'新批分类':json.dumps(summary['tables'],ensure_ascii=False),'人工确认':'0；全部候选','全球收齐':'否；本次只是一批有界检索','跨批次归并':'只标记相同URL，未将不同来源或时间强制合并','协议版本':'本地Overleaf11d00e6，远端认证失败，在线最新未核验'}.items():s.append([k,v])
w.save(out/'GLAB_cumulative_dec19.xlsx')
summary['baseline_sheet_rows']=prior;summary['baseline_same_url_count']=sum(row['来源链接'].strip().rstrip('/') in old_urls for rows in tables.values() for row in rows)
(out/'collection-summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(summary['tables'],ensure_ascii=False))
