"""Deterministic hierarchical upserts; agent supplies document descriptions.
No CLI bulk importer: intended to be called by the ingestion MCP tool.
"""
import json
import math
from pathlib import Path
from .corpus import document_record, source
from .schema import ensure_indices, INDICES
from .embeddings import DIMENSIONS
import os
import tempfile


def mark_document_indexed(root, document_id, expected_hash):
    """Update L0 only after successful hierarchical indexing."""
    catalog_path = Path(root) / 'catalog.json'

    entries = json.loads(
        catalog_path.read_text(encoding='utf-8-sig')
    )

    matches = [
        e for e in entries
        if e['document_id'] == document_id
    ]

    if len(matches) != 1:
        raise ValueError('Expected exactly one catalog document')

    entry = matches[0]

    if entry['content_hash'] != expected_hash:
        raise ValueError('Catalog content changed during indexing')

    if entry.get('hierarchical_indexing_status') == 'indexed':
        return

    entry['hierarchical_indexing_status'] = 'indexed'

    # Atomic replacement protects against partially written catalogs.
    fd, temp_path = tempfile.mkstemp(
        prefix='.catalog-',
        suffix='.tmp',
        dir=catalog_path.parent
    )

    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(entries, f, ensure_ascii=False, indent=2)
            f.write('\n')
            f.flush()
            os.fsync(f.fileno())

        os.replace(temp_path, catalog_path)

    finally:
        if os.path.exists(temp_path):
            os.unlink(temp_path)
def index_document(root, es, embedder, document_id, description, summary):
    root = Path(root).resolve()
    entries = json.loads((root / 'catalog.json').read_text(encoding='utf-8-sig'))
    matches = [e for e in entries if e['document_id'] == document_id]
    if len(matches) != 1:
        raise ValueError('Expected exactly one catalog document')
    if not (0 < len(description.strip()) <= 1000 and 0 < len(summary.strip()) <= 4000):
        raise ValueError('Description/summary missing or too long')
    entry = matches[0]
    record, fragments = document_record(root, entry, description, summary)
    lines = source(root, entry)
    if [n for f in fragments for n in range(f['start_line'], f['end_line']+1)] != list(range(1, len(lines)+1)):
        raise ValueError('Incomplete source coverage')
    for f in fragments:
        if f['text'] != '\n'.join(lines[f['start_line']-1:f['end_line']]):
            raise ValueError('Fragment text mismatch')
    ensure_indices(es)
    pending = []
    def prepare(level, key, body, text):
        idx = INDICES[level]
        if es.exists(index=idx, id=key):
            old = es.get(index=idx, id=key)['_source']
            if any(old.get(k) != v for k,v in body.items() if k not in ('description','summary')):
                raise ValueError('Changed source or layout: version management not supported')
        else:
            pending.append((idx, key, body, text))
    for f in fragments:
        prepare('L2', f['fragment_id'], f, f['text'] or f['title'])
    prepare('L1', document_id, record, '\n'.join(record[k] for k in ('title','description','summary','structure')))
    vectors = embedder.encode([item[3] for item in pending]) if pending else []
    if len(vectors) != len(pending):
        raise ValueError('Embedding batch length mismatch')
    for vector in vectors:
        if len(vector) != DIMENSIONS or not all(math.isfinite(x) for x in vector) or not any(vector):
            raise ValueError('Invalid embedding')
    for (idx, key, body, _), vector in zip(pending, vectors):
        es.index(index=idx, id=key, document=body | {'embedding':vector}, refresh=False)
    written = len(pending)
    es.indices.refresh(index=','.join(INDICES.values()))
    counts = {level:es.count(index=idx, query={'term':{'document_id':document_id}})['count'] for level,idx in INDICES.items()}
    if counts != {'L1': 1, 'L2': len(fragments)}:
        raise ValueError(f'Unexpected indexed counts: {counts}')

    # Update catalog metadata only after successful verification.
    mark_document_indexed(
        root,
        document_id,
        entry['content_hash'],
    )

    return {
        'ok': True,
        'document_id': document_id,
        'counts': counts,
        'new_records': written,
    }
