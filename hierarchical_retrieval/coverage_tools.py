"""Frozen scope validation and bounded, non-ranked enumeration helpers."""
from .corpus import manifest


def frozen_documents(workspace, folder):
    return sorted([e for e in manifest(workspace) if not folder or e['path'].startswith(folder.rstrip('/')+'/')], key=lambda e:e['document_id'])


def validate_scope(workspace, scan):
    if frozen_documents(workspace, scan['folder']) != scan['docs']:
        raise ValueError('Frozen scope changed; start a new scan')


def result_page(rows, offset=0, size=2):
    if offset < 0 or not 1 <= size <= 2:
        raise ValueError('Invalid page bounds')
    return dict(items=rows[offset:offset+size], total=len(rows), next_offset=offset+size if offset+size<len(rows) else None)


def check_page(raw, offset):
    if not raw.get('ok') or raw.get('ranked') or not isinstance(raw.get('total'),int):
        raise ValueError('Expected complete non-ranked page')
    end=offset+len(raw['items'])
    expected=end if end<raw['total'] else None
    if offset < 0 or end > raw['total'] or raw.get('next_offset') != expected or (expected is not None and end<=offset):
        raise ValueError('Invalid enumeration cursor')
    return raw


def literal_phrase(assignment):
    import re
    match = re.search(r'(?:literal phrase|exact phrase|exact query|literal string)\s+["“]([^"”]+)["”]', assignment, re.I)
    return match.group(1) if match else None


def requested_searches(assignment):
    """Recognize explicit quoted enumeration requests; semantic tasks remain agentic."""
    import re
    phrase = literal_phrase(assignment)
    if phrase is None or not re.search(r'enumerat|all pages|paginat', assignment, re.I):
        return []
    return [dict(method=m, level='L2', query=phrase) for m, pattern in [('grep', r'\bgrep\b'), ('fulltext', r'full[- ]?text')] if re.search(pattern, assignment, re.I)]


def enumeration_progress(pages, request):
    offset=0; count=0; total=None; n=0
    for p in pages:
        if any(p.get(k)!=v for k,v in request.items()): continue
        if offset is None or p['offset']!=offset: continue
        raw=check_page(p['result'],offset)
        if total is not None and total!=raw['total']: raise ValueError('Search total changed')
        total=raw['total']; count+=len(raw['items']); n+=1; offset=raw['next_offset']
    return dict(**request,pages=n,returned=count,total=total,next_offset=offset,completed=offset is None)
