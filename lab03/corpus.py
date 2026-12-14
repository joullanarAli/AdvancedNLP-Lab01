"""Deterministic source layout; summaries are supplied by the ingestion agent."""
import hashlib
import json
import re
from pathlib import Path


def digest(data):
    return hashlib.sha256(data).hexdigest()


def source(root, entry):
    root = Path(root).resolve()
    rel = Path(entry['current_path'])
    if rel.is_absolute() or '..' in rel.parts or not rel.parts or rel.parts[0] != 'data':
        raise ValueError('Invalid source path')
    path = (root / rel).resolve()
    if not path.is_relative_to(root / 'data') or not path.is_file():
        raise ValueError('Source outside data or missing')
    raw = path.read_bytes()
    if digest(raw) != entry['content_hash']:
        raise ValueError('Source hash mismatch')
    return raw.decode('utf-8-sig').splitlines()


def layout(root, entry, max_chars=1200, max_lines=12):
    if max_chars < 1 or max_lines < 1:
        raise ValueError('Invalid fragment bounds')
    lines = source(root, entry)
    sections, fragments = [], []
    section = None
    page = None
    pending = []
    def flush():
        if not pending:
            return
        a, b = pending[0][0], pending[-1][0]
        fid = f"{entry['document_id']}:{a}-{b}"
        fragments.append(dict(document_id=entry['document_id'], fragment_id=fid,
            section_id=section['section_id'], path=entry['current_path'], title=entry['title'],
            folder=str(Path(entry['current_path']).parent.as_posix()), content_hash=entry['content_hash'],
            start_line=a, end_line=b, page=page, text='\n'.join(t for _,t in pending)))
        section['fragment_ids'].append(fid)
        section['end_line'] = b
        pending.clear()
    for i, line in enumerate(lines, 1):
        marker = re.fullmatch(r'=== PAGE (\d+) ===', line.strip())
        heading = re.match(r'^#{1,6}\s+(.+)$', line)
        if section is None or marker or heading:
            flush()
            if marker:
                page = int(marker.group(1))
            section = dict(section_id=f"{entry['document_id']}:s{i}", title=heading.group(1) if heading else line if marker else 'Introduction', start_line=i, end_line=i, fragment_ids=[])
            sections.append(section)
        if pending and (len(pending) >= max_lines or sum(len(t)+1 for _,t in pending)+len(line)>max_chars):
            flush()
        pending.append((i,line))
    flush()
    return sections, fragments


def document_record(root, entry, description, summary):
    if not description.strip() or not summary.strip():
        raise ValueError('Agent description and summary required')
    sections, fragments = layout(root, entry)
    return dict(document_id=entry['document_id'], path=entry['current_path'], title=entry['title'],
        folder=Path(entry['current_path']).parent.as_posix(), content_hash=entry['content_hash'],
        description=description, summary=summary, sections=sections,
        structure='\n'.join(f"{s['title']} (lines {s['start_line']}-{s['end_line']})" for s in sections)), fragments


def manifest(root):
    entries = json.loads((Path(root)/'catalog.json').read_text(encoding='utf-8-sig'))
    seen = set()
    for e in entries:
        if e['document_id'] in seen:
            raise ValueError('Duplicate document ID')
        seen.add(e['document_id'])
        source(root,e)
    return [dict(document_id=e['document_id'],path=e['current_path'],title=e['title'],content_hash=e['content_hash']) for e in entries]
