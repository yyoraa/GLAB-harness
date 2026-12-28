"""Bounded, lossless document windows with explicit incomplete-context status."""
import hashlib
from .core import write, digest, validate, review_checks


def split_document(text, limit, max_chunks=1, overlap=1000):
    if type(limit) is not int or limit < 1:
        raise ValueError('max_source_chars must be a positive integer')
    if type(max_chunks) is not int or not 1 <= max_chunks <= 32:
        raise ValueError('max_source_chunks must be between 1 and 32')
    if type(overlap) is not int or not 0 <= overlap < limit:
        raise ValueError('source_chunk_overlap must be nonnegative and below max_source_chars')
    windows=[]; start=0
    while start < len(text):
        if len(windows) >= max_chunks:
            raise ValueError('Source exceeds configured chunk budget; no partial document admitted')
        end=min(start+limit,len(text))
        windows.append({'index':len(windows)+1,'start':start,'end':end,
                        'page_start':text.count('\f',0,start)+1,
                        'page_end':text.count('\f',0,end-1)+1,
                        'text_sha256':hashlib.sha256(text[start:end].encode()).hexdigest()})
        if end==len(text): break
        start=end-overlap
    return windows


class LongDocuments:
    def prepare_document(self, sid, source):
        limit=self.config.get('max_source_chars',40000)
        chunks=split_document(source['text'],limit,self.config.get('max_source_chunks',1),
                              self.config.get('source_chunk_overlap',min(1000,limit//10)))
        if len(chunks)>1:
            # Context review is a separate Main-selected action after blind audit.
            source['document_chunks']=chunks
            source['cross_chunk_review_required']=True
            self.states[sid]['document_coverage']={
                'chunks':chunks,'stages':{},'source_text_sha256':source['text_sha256'],
                'page_number_basis':'form-feed text pages, not printed page labels',
                'cross_chunk_review_required':True}
            self.errors.append({'stage':'document_context','source_id':sid,
                                'error':'Segmented reading requires cross-chunk context review; not whole-document verified'})
            self.save_document_coverage(sid)
        return source

    def save_document_coverage(self,sid):
        write(self.root/'document_coverage'/f'{sid}.json',self.states[sid]['document_coverage'])

    def document_call(self, role, payload, key, sid):
        source=self.sources[sid]
        chunks=source.get('document_chunks')
        if not chunks: return self.model.call(role,payload,key)
        coverage=self.states[sid]['document_coverage']
        progress={'role':role,'completed':[],'total':len(chunks),'complete':False}
        coverage['stages'][key+':'+role]=progress
        self.save_document_coverage(sid)
        records=[]; checks=[]; seen=set(); extracted={}
        for chunk in chunks:
            index=chunk['index']; text=source['text'][chunk['start']:chunk['end']]
            part={**payload,'source':text,'document_window':chunk,
                  'document_instruction':'This is a partial document window. Use only its evidence. '
                  'Do not infer absence across the document or join distant contexts. '
                  'Missing context must remain uncertain.'}
            # Keep per-window candidates separate; an auditor never sees them.
            prior=coverage.get('extracted_records',{}).get(str(index),[])
            if 'records' in part: part['records']=prior
            if 'previous_records' in part: part['previous_records']=prior
            result=self.model.call(role,part,f'{key}:chunk:{index}')
            if role=='checker':
                if not review_checks(result): raise ValueError('Malformed chunk checker result')
                checks.append(result)
            else:
                found=result.get('records')
                if not isinstance(found,list) or len(found)>100:
                    raise ValueError('Expected at most 100 records per chunk')
                if any(validate(r,{'text':text}) for r in found):
                    raise ValueError('Chunk records contain unsupported evidence')
                extracted[str(index)]=found
                for record in found:
                    fingerprint=digest(record)
                    if fingerprint not in seen:
                        seen.add(fingerprint);records.append(record)
                if len(records)>1000: raise ValueError('Document record budget exceeded')
            progress['completed'].append(index)
            self.save_document_coverage(sid)
        progress['complete']=True
        if role=='extractor': coverage['extracted_records']=extracted
        self.save_document_coverage(sid)
        if role=='checker':
            verdict='human' if any(c['verdict']=='human' for c in checks) else ('rework' if any(c['verdict']=='rework' for c in checks) else 'pass')
            return {'verdict':verdict,'issues':[f'chunk {i}: {issue}' for i,c in enumerate(checks,1) for issue in c['issues']]}
        return {'records':records}

    def reset_context_review(self, sid):
        """A new extraction invalidates all prior semantic review decisions."""
        source=self.sources[sid]
        if not source.get('document_chunks'): return
        source['cross_chunk_review_required']=True
        coverage=self.states[sid]['document_coverage']
        coverage['cross_chunk_review_required']=True
        coverage.pop('context_review',None)
        for error in self.errors:
            if error.get('stage')=='document_context' and error.get('source_id')==sid:
                error.pop('resolved_by_revision',None)
        self.save_document_coverage(sid)

    def context_review_ready(self, sid):
        s=self.states[sid]
        return (bool(self.sources.get(sid,{}).get('document_chunks')) and
                s['stage']=='resolved' and not s['failed'] and not s['escalated'] and
                s['audit_done'] and s['check'] and s['check']['verdict']=='pass' and
                not s['hard_errors'] and
                not any(a.get('source_id')==sid and a.get('version',s['version'])==s['version']
                        and (a.get('disagrees') or a.get('error')) for a in self.audit) and
                self.sources[sid].get('cross_chunk_review_required',False))

    def review_document_context(self, sid):
        """Scan each candidate against every window, then reconcile cited context.

        This is model review, never human verification or an exhaustive search
        guarantee. Quotes are checked locally; semantic relations remain model judgments.
        """
        import json
        s=self.states[sid]; source=self.sources[sid]; coverage=s['document_coverage']
        review={'version':s['version'],'source_text_sha256':source['text_sha256'],
                'complete':False,'records':[],'verdict':None}
        coverage['context_review']=review
        self.save_document_coverage(sid)
        limit=self.config.get('max_context_review_chars',90000)
        if type(limit)!=int or not 1000<=limit<=90000:
            raise ValueError('max_context_review_chars must be between 1000 and 90000')
        for i,record in enumerate(s['records']):
            item={'record_index':i,'record_fingerprint':digest(record),'windows':[],
                  'complete':False,'verdict':None}
            review['records'].append(item)
            self.save_document_coverage(sid)
            prefix=f'{sid}:context:v{s["version"]}:record:{i+1}'
            for chunk in source['document_chunks']:
                text=source['text'][chunk['start']:chunk['end']]
                result=self.model.call('checker',{
                    'stage':'cross_chunk_scan','source_id':sid,'source':text,
                    'document_window':chunk,'record':record},f'{prefix}:chunk:{chunk["index"]}')
                relation=result.get('relation'); quotes=result.get('quotes'); issues=result.get('issues')
                if relation not in ('support','unrelated','conflict','uncertain'):
                    raise ValueError('Malformed cross-chunk relation')
                if (not isinstance(quotes,list) or len(quotes)>8 or
                    any(not isinstance(q,str) or not q.strip() or q not in text for q in quotes) or
                    not isinstance(issues,list) or len(issues)>20 or
                    any(not isinstance(x,str) or len(x)>2000 for x in issues) or
                    (relation in ('support','conflict') and not quotes)):
                    raise ValueError('Cross-chunk finding lacks bounded verbatim evidence')
                if sum(map(len,quotes))>8000:
                    raise ValueError('Cross-chunk evidence budget exceeded; no truncation')
                finding={'chunk_index':chunk['index'],'relation':relation,'issues':issues,
                         'quotes':[{'text':q,'start':chunk['start']+text.index(q),
                                    'end':chunk['start']+text.index(q)+len(q)} for q in quotes]}
                item['windows'].append(finding)
                self.save_document_coverage(sid)
            packet={'stage':'cross_chunk_summary','source_id':sid,'record':record,
                    'findings':item['windows'],'source_text_sha256':source['text_sha256']}
            if len(json.dumps(packet,ensure_ascii=False))>limit:
                result={'verdict':'human','issues':['Cross-chunk evidence exceeds review input budget; not truncated']}
            else:
                result=self.model.call('checker',packet,prefix+':summary')
                if not review_checks(result): raise ValueError('Malformed cross-chunk summary')
            # A summary cannot waive explicit conflicts, ambiguity, or absent support.
            relations=[f['relation'] for f in item['windows']]
            forced=('rework' if 'conflict' in relations else
                    'human' if 'uncertain' in relations or 'support' not in relations else None)
            if forced and result['verdict']=='pass':
                result={'verdict':forced,'issues':result['issues']+['Window findings prevent approval']}
            item.update(complete=True,verdict=result['verdict'],issues=result['issues'])
            self.save_document_coverage(sid)
        verdicts=[r['verdict'] for r in review['records']]
        # Empty extraction has no candidate context to approve; blind audit still ran.
        verdict='human' if 'human' in verdicts else 'rework' if 'rework' in verdicts else 'pass'
        review.update(complete=True,verdict=verdict)
        if verdict=='pass':
            source['cross_chunk_review_required']=False
            coverage['cross_chunk_review_required']=False
            for error in self.errors:
                if error.get('stage')=='document_context' and error.get('source_id')==sid:
                    error['resolved_by_revision']=s['version']
        else:
            s['check']={'verdict':verdict,'issues':[
                f'record {r["record_index"]+1}: {issue}' for r in review['records'] for issue in r.get('issues',[])] or
                ['Cross-chunk context remains unresolved']}
            s['stage']='needs_decision'
        self.save_document_coverage(sid)
