"""Selective UTF-8 document access; page markers are exact standalone lines."""
import hashlib
import re
from harness.guardrails import resolve_workspace_path
from harness.task import ProcessedRange

PAGE = re.compile(r'^=== PAGE (\d+) ===$')

class Documents:
    def __init__(self, store, task_id):
        self.store, self.task_id = store, task_id

    def _scan(self, path):
        state = self.store.load_task(self.task_id)
        target = resolve_workspace_path(state.spec.root, path)
        raw = target.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        lines = raw.decode('utf-8-sig').splitlines()
        doc_id = hashlib.sha256(path.replace('\\','/').encode()).hexdigest()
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
        if last > len(lines): raise ValueError('Range outside document')
        text = '\n'.join(lines[first-1:last])
        if len(text.encode()) > 24000: raise ValueError('Use smaller line ranges')
        record = ProcessedRange(document_id=doc_id,path=path,content_hash=digest,start_line=first,end_line=last,start_page=start if pages else None,end_page=end if pages else None)
        state = self.store.load_task(self.task_id)
        if not any(r.model_dump(exclude={'processed_at'}) == record.model_dump(exclude={'processed_at'}) for r in state.progress.processed_ranges):
            state.progress.processed_ranges.append(record)
            self.store.save_task(state,event_type='document_range_read')
        return record.model_dump(mode='json') | {'text':text}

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
