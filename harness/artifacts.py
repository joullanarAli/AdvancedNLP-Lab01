"""Durable task-scoped immutable artifacts; SQLite stores full UTF-8 content atomically."""
import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from harness.guardrails import resolve_workspace_path


class ArtifactStore:
    def __init__(self, root, task_id):
        self.root = Path(root).resolve(strict=True)
        if not isinstance(task_id, str) or not task_id.strip():
            raise ValueError('Missing task identity')
        self.task_id = task_id
        self.path = resolve_workspace_path(self.root, 'artifacts/outputs.sqlite3')
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db, db:
            db.execute('''CREATE TABLE IF NOT EXISTS artifacts (
                task_id TEXT NOT NULL, artifact_id TEXT NOT NULL,
                operation_key TEXT NOT NULL, source TEXT NOT NULL,
                digest TEXT NOT NULL, content BLOB NOT NULL,
                PRIMARY KEY(task_id, artifact_id), UNIQUE(task_id, operation_key))''')

    def _connect(self):
        path = resolve_workspace_path(self.root, 'artifacts/outputs.sqlite3')
        db = sqlite3.connect(path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA synchronous=FULL')
        return db

    def put(self, operation_key, source, text):
        if not operation_key or not source or not isinstance(text, str):
            raise ValueError('Invalid artifact')
        raw = text.encode('utf-8')
        digest = hashlib.sha256(raw).hexdigest()
        aid = hashlib.sha256(json.dumps([self.task_id, operation_key], ensure_ascii=False).encode()).hexdigest()
        with closing(self._connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM artifacts WHERE task_id=? AND operation_key=?', (self.task_id, operation_key)).fetchone()
            if row is None:
                db.execute('INSERT INTO artifacts VALUES (?,?,?,?,?,?)', (self.task_id, aid, operation_key, source, digest, raw))
            elif row['digest'] != digest or row['source'] != source or row['content'] != raw:
                raise ValueError('Conflicting artifact replay')
        return aid

    def _row(self, aid):
        with closing(self._connect()) as db:
            row = db.execute('SELECT * FROM artifacts WHERE task_id=? AND artifact_id=?', (self.task_id, aid)).fetchone()
        if row is None:
            raise KeyError(aid)
        if hashlib.sha256(row['content']).hexdigest() != row['digest']:
            raise ValueError('Artifact integrity failure')
        return row

    def metadata(self, aid):
        row = self._row(aid)
        return {k: row[k] for k in ('artifact_id','operation_key','source','digest')} | {'bytes': len(row['content'])}

    def read(self, aid, start=0, length=1000):
        if type(start) is not int or type(length) is not int or start < 0 or not 1 <= length <= 10000:
            raise ValueError('Invalid character range')
        text = self._row(aid)['content'].decode('utf-8')
        return {'artifact_id': aid, 'start': start, 'end': min(start+length,len(text)), 'total_chars': len(text), 'text': text[start:start+length]}

    def search(self, aid, query, limit=10):
        if not query or type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError('Invalid search')
        text = self._row(aid)['content'].decode('utf-8')
        hits = []
        pos = 0
        while len(hits) < limit:
            pos = text.find(query, pos)
            if pos < 0:
                break
            hits.append({'start': pos, 'end': pos+len(query)})
            pos += len(query)
        return hits
