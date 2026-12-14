"""Durable, exact retrieval observations scoped to a graph thread."""
import json
import sqlite3
from contextlib import closing

class Observations:
    def __init__(self, root, parent, child):
        self.path = root / 'artifacts' / 'lab03_observations.sqlite3'
        self.parent, self.child = parent, child
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS observations (id INTEGER PRIMARY KEY, parent TEXT, child TEXT, payload TEXT)')
    def add(self, name, args, result):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('INSERT INTO observations(parent,child,payload) VALUES (?,?,?)', (self.parent,self.child,json.dumps(dict(tool=name,args=args,result=result),ensure_ascii=False)))
    def rows(self):
        with closing(sqlite3.connect(self.path)) as db:
            return [json.loads(r[0]) for r in db.execute('SELECT payload FROM observations WHERE parent=? AND child=? ORDER BY id',(self.parent,self.child))]

def search_fact(row):
    r=row['result']; a=row['args']; name=row['tool']
    return dict(tool=name,query=a.get('query'),level=a.get('level'),scope={k:a[k] for k in ('folder','document_id') if a.get(k)},offset=a.get('offset',0),returned=len(r.get('items',[])),total=r.get('total'),next_offset=r.get('next_offset'),ranked=r.get('ranked',False),hits=[{k:v for k,v in x.items() if k in ('document_id','fragment_id','line','score')} for x in r.get('items',[])])


def observation_key(name, args):
    a = {k:v for k,v in args.items() if v is not None and v != ''}
    if name.startswith('search_') or name in ('corpus_list','list_fragments','document_structure'):
        a.setdefault('size',2)
        if name != 'search_vector': a.setdefault('offset',0)
    return json.dumps([name,a],sort_keys=True,ensure_ascii=False)


def unique_rows(rows):
    seen=set(); result=[]
    for row in rows:
        key=observation_key(row['tool'],row['args'])
        if key not in seen:
            seen.add(key); result.append(row)
    return result


def compact_fact(row):
    f=search_fact(row)
    f['hits']=[{k:v for k,v in h.items() if k != 'document_id' or 'fragment_id' not in h} for h in f['hits']]
    return f
