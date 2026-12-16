"""Atomic local report state; only small references cross Temporal boundaries."""
import json
import os
import tempfile
from pathlib import Path
from hashlib import sha256


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        f.write(data); f.flush(); os.fsync(f.fileno())
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def save(path, value):
    atomic(path, json.dumps(value, ensure_ascii=False, indent=2).encode('utf-8'))


def load(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def run_key(workflow_id):
    return sha256(workflow_id.encode()).hexdigest()


def snapshot(entries):
    return sorted([e.copy() for e in entries if not e['current_path'].startswith('data/_reports/')], key=lambda e:e['document_id'])


def render(state):
    docs = state['docs']; results = state['results']
    missing = [e for e in docs if e['document_id'] not in results]
    lines = ['# Corpus topic report', '', 'Period: '+state['period'], 'Run: '+state['id'],
             f'Coverage: {len(results)}/{len(docs)} documents',
             'Status: '+('partial' if missing else 'complete'), '', '## Topics']
    groups = {}
    for rows in results.values():
        for row in rows:
            groups.setdefault(row['topic'].strip().casefold(), []).append(row)
    for topic, rows in sorted(groups.items()):
        lines.extend(['', '### '+topic])
        for r in rows:
            source_link = "../" + r["path"].removeprefix("data/")
            lines.extend(['- '+r['description'], f"  Source: [{r['path']}]({source_link}) — document `{r['document_id']}`, L2 `{r['fragment_id']}`, lines {r['start_line']}–{r['end_line']}", '  > '+r['quote'].replace('\n','\n  > ')])
    lines.extend(['','## Frozen corpus'])
    lines.extend(f"- {e['document_id']} — {e['current_path']} — {'read' if e['document_id'] in results else 'unread'}" for e in docs)
    lines.extend(['','## Omissions'])
    lines.extend(f"- {e['current_path']}: {state.get('errors',{}).get(e['document_id'], 'Not analyzed within limits')}" for e in missing)
    return '\n'.join(lines)+'\n'
