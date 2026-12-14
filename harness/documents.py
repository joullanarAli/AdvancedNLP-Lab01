"""Selective UTF-8 document access; page markers are exact standalone lines."""
import hashlib
import re
import json
from harness.guardrails import resolve_workspace_path
from harness.task import ProcessedRange, EvidenceRecord, TaskKind

PAGE = re.compile(r'^=== PAGE (\d+) ===$')

class Documents:
    def __init__(self, store, task_id, identity_resolver=None):
        self.store, self.task_id = store, task_id
        self.identity_resolver = identity_resolver

    def _scan(self, path):
        state = self.store.load_task(self.task_id)
        target = resolve_workspace_path(state.spec.root, path)
        raw = target.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        lines = raw.decode('utf-8-sig').splitlines()
        doc_id = hashlib.sha256(path.replace('\\','/').encode()).hexdigest()
        if self.identity_resolver:
            doc_id = self.identity_resolver(path, digest) or doc_id
        return doc_id, digest, lines

    def read(self, path, start, end, *, pages=False):
        if type(start) is not int or type(end) is not int or not 1 <= start <= end or end-start >= (4 if pages else 100):
            raise ValueError('Invalid or oversized range')
        doc_id, digest, lines = self._scan(path)
        bounds = {}
        for i, line in enumerate(lines, 1):
            match = PAGE.fullmatch(line)
            if match:
                number = int(match[1])
                if number in bounds: raise ValueError('Duplicate page marker')
                bounds[number] = i
        first, last = start, end
        if pages:
            if any(p not in bounds for p in range(start,end+1)): raise ValueError('Unknown page')
            first = bounds[start]
            last = min((v-1 for v in bounds.values() if v > bounds[end]), default=len(lines))
        if not lines and first == 1 and not pages:
            return {"document_id":doc_id,"content_hash":digest,"path":path,"text":"","total_lines":0,"total_pages":0,"clamped":True}
        if first > len(lines): raise ValueError(f'Range outside document; total lines={len(lines)}')
        last = min(last, len(lines))
        text = '\n'.join(lines[first-1:last])
        if len(text.encode()) > 24000: raise ValueError('Use smaller line ranges')
        record = ProcessedRange(document_id=doc_id,path=path,content_hash=digest,start_line=first,end_line=last,start_page=start if pages else None,end_page=end if pages else None)
        state = self.store.load_task(self.task_id)
        changed = False
        if not any(r.model_dump(exclude={'processed_at'}) == record.model_dump(exclude={'processed_at'}) for r in state.progress.processed_ranges):
            state.progress.processed_ranges.append(record)
            changed = True
        # Preserve source passages, not inferred claims. JSON metadata is not evidence.
        if text.strip() and path.lower().endswith(('.md', '.txt')):
            def page_at(line):
                return next((p for p, pos in sorted(bounds.items(), key=lambda x:x[1], reverse=True) if pos <= line), None)
            p1, p2 = page_at(first), page_at(last)
            key = hashlib.sha256(json.dumps([doc_id,digest,first,last]).encode()).hexdigest()
            if not any(e.evidence_id == key or (e.document_id == doc_id and e.content_hash == digest and e.start_line == first and e.end_line == last) for e in state.progress.evidence):
                state.progress.evidence.append(EvidenceRecord(evidence_id=key,claim='Verbatim source passage (not an inferred conclusion)',quote=text,source_kind=TaskKind.LOCAL,source_ref=path,document_id=doc_id,content_hash=digest,start_line=first,end_line=last,start_page=p1 if p2 is not None else None,end_page=p2 if p1 is not None else None))
                changed = True
        if changed:
            self.store.save_task(state,event_type='document_range_read')
        return record.model_dump(mode='json') | {'text':text,'total_lines':len(lines),'total_pages':len(bounds),'clamped':not pages and last != end}

    def search(self,path,query,limit=10):
        if not query or type(limit) is not int or not 1<=limit<=30: raise ValueError('Invalid search')
        doc_id,digest,lines=self._scan(path)
        hits=[]; page=None
        for i,line in enumerate(lines,1):
            m=PAGE.fullmatch(line)
            if m: page=int(m[1])
            if query.casefold() in line.casefold():
                hits.append({'line':i,'page':page,'excerpt':line[:300]})
                if len(hits)==limit: break
        return {'document_id':doc_id,'content_hash':digest,'path':path,'hits':hits}
