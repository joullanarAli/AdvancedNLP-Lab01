"""Read-only retrieval over a fixed corpus. Cursors are offsets in stable ID order."""
import json
from pathlib import Path
from .corpus import manifest, source, document_record
from .schema import INDICES
from .embeddings import IsolatedEmbedder


def page(rows, offset=0, size=5):
    if offset < 0 or not 1 <= size <= 20:
        raise ValueError('Invalid offset or page size (1..20)')
    return dict(ok=True, items=rows[offset:offset+size], total=len(rows),
                next_offset=offset+size if offset+size<len(rows) else None)


class Retrieval:
    def __init__(self, root, es):
        self.root, self.es = Path(root), es

    def entries(self, folder='', document_id=''):
        rows=manifest(self.root)
        return sorted([r for r in rows if (not folder or r['path'].startswith(folder.rstrip('/')+'/')) and (not document_id or r['document_id']==document_id)], key=lambda r:r['document_id'])

    def l0(self, folder='', offset=0, size=5):
        rows=self.entries(folder)
        return page([r | {'l1_id':r['document_id'], 'folder':str(Path(r['path']).parent.as_posix())} for r in rows],offset,size)

    def get(self, level, key):
        return self.es.get(index=INDICES[level],id=key,source_excludes=['embedding'])['_source']

    def l1(self, document_id, offset=0, size=5):
        r=self.get('L1',document_id)
        sections=r.pop('sections')
        r.pop('structure',None)
        return dict(ok=True, document=r, sections=page(sections,offset,size))

    def rows(self, level, folder='', document_id='', query=None):
        if level not in INDICES: raise ValueError('Expected L1 or L2')
        ids=[r['document_id'] for r in self.entries(folder,document_id)]
        if not ids: return []
        q={'bool':{'filter':[{'terms':{'document_id':ids}}], 'must':[query] if query else []}}
        sort=[{'document_id':'asc'}]+([{'start_line':'asc'}] if level=='L2' else [])
        out=[]; after=None
        while True:
            args=dict(index=INDICES[level],query=q,sort=sort,size=100,source_excludes=['embedding'],track_total_hits=True)
            if after is not None: args['search_after']=after
            result=self.es.search(**args)
            if result.get('timed_out') or result.get('_shards',{}).get('failed'): raise RuntimeError('Incomplete ES search')
            hits=result['hits']['hits']
            out.extend(h['_source'] for h in hits)
            if len(hits)<100: break
            after=hits[-1]['sort']
        return out

    def fragments(self, document_id, section_id='', offset=0, size=5):
        return page([r for r in self.rows('L2',document_id=document_id) if not section_id or r['section_id']==section_id],offset,size)

    def fragment(self, fragment_id):
        r=self.get('L2',fragment_id)
        rows=self.rows('L2',document_id=r['document_id']); ids=[x['fragment_id'] for x in rows]; i=ids.index(fragment_id)
        return dict(ok=True, fragment=r, l1_id=r['document_id'], previous=ids[i-1] if i else None, next=ids[i+1] if i+1<len(ids) else None)

    def read_range(self, document_id, start_line=1, end_line=12, page_number=None):
        entries=self.entries(document_id=document_id)
        if len(entries)!=1: raise ValueError('Unknown document')
        e=entries[0]; lines=source(self.root,e|{'current_path':e['path']})
        if page_number is not None:
            matches=[r for r in self.rows('L2',document_id=document_id) if r['page']==page_number]
            return page(matches,start_line-1,min(20,end_line-start_line+1))
        if not 1<=start_line<=end_line<=len(lines) or end_line-start_line>=100: raise ValueError('Invalid line range (max 100 lines)')
        return dict(ok=True,document_id=document_id,path=e['path'],start_line=start_line,end_line=end_line,text='\n'.join(lines[start_line-1:end_line]),fragment_ids=[r['fragment_id'] for r in self.rows('L2',document_id=document_id) if r['start_line']<=end_line and r['end_line']>=start_line])

    def fulltext(self, level, query, folder='', document_id='', offset=0,size=5):
        if not query.strip(): raise ValueError('Empty query')
        fields=['title','description','summary','structure'] if level=='L1' else ['text']
        return page(self.rows(level,folder,document_id,{'multi_match':{'query':query,'fields':fields}}),offset,size)

    def grep(self, level, query, folder='', document_id='', offset=0,size=5):
        if not query: raise ValueError('Empty literal')
        matches=[]
        for r in self.rows(level,folder,document_id):
            for field in (['structure','summary'] if level=='L1' else ['text']):
                for i,line in enumerate(r[field].splitlines()):
                    if query in line:
                        matches.append({k:r[k] for k in ('document_id','path','title','fragment_id','page') if k in r}|{'field':field,'line':i+r.get('start_line',1),'text':line})
        return page(matches,offset,size)

    def vector(self,level,query,folder='',document_id='',size=5):
        if level not in INDICES or not query.strip() or not 1<=size<=20: raise ValueError('Invalid vector request')
        ids=[r['document_id'] for r in self.entries(folder,document_id)]
        if not ids:return dict(ok=True,items=[])
        v=IsolatedEmbedder().encode([query])[0]
        res=self.es.search(index=INDICES[level],size=size,source_excludes=['embedding'],knn={'field':'embedding','query_vector':v,'k':size,'num_candidates':max(100,size),'filter':{'terms':{'document_id':ids}}})
        if res.get('timed_out') or res.get('_shards',{}).get('failed'):raise RuntimeError('Incomplete vector search')
        return dict(ok=True,items=[h['_source']|{'score':h['_score']} for h in res['hits']['hits']],ranked=True)

    def audit(self):
        entries=self.entries(); l1=self.rows('L1'); l2=self.rows('L2'); expected=[]
        if len(l1)!=len(entries): raise ValueError('L1 count mismatch')
        for e in entries:
            r=self.get('L1',e['document_id']); record,fragments=document_record(self.root,e|{'current_path':e['path']},r['description'],r['summary'])
            if r!=record: raise ValueError('L1 mismatch: '+e['path'])
            expected.extend(fragments)
        if sorted(expected,key=lambda x:x['fragment_id'])!=sorted(l2,key=lambda x:x['fragment_id']):raise ValueError('L2 source/layout mismatch')
        for level,n in [('L1',len(l1)),('L2',len(l2))]:
            if self.es.count(index=INDICES[level])['count']!=n:raise ValueError('Unexpected index records')
        if len(l1)<40 or len(l2)<200:raise ValueError('Corpus below minimum')
        return dict(ok=True,documents=len(l1),fragments=len(l2),manifest=entries)
