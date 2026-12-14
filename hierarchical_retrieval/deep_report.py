"""Deterministic presentation of observed retrieval facts, never model-generated counts."""
from .observations import unique_rows, search_fact


def render_deep_report(child, rows, status):
    rows = unique_rows([r for r in rows if r['result'].get('ok')])
    out = [f'Deep research task: {child}', f'Research status: {status}',
           'Observed search statistics (each query and scope reported separately):']
    for r in rows:
        if not r['tool'].startswith('search_'):
            continue
        f = search_fact(r)
        scope = ', '.join(f'{k}={v}' for k,v in f['scope'].items()) or 'whole corpus'
        count = (f"ranked top-{f['returned']} returned (total unknown)" if f['ranked'] else
                 f"total={f['total']}, returned={f['returned']}, offset={f['offset']}, next_offset={f['next_offset']}")
        out.append(f"- {f['tool']} {f['level']} | {f['query']!r} | {scope}: {count}")
        for h in f['hits']:
            out.append('  '+str(h.get('fragment_id', h.get('document_id'))) +
                       (f" line={h['line']}" if 'line' in h else '') +
                       (f" score={h['score']}" if 'score' in h else ''))
    out.append('Verified original L2 evidence:')
    for r in rows:
        if r['tool']=='read_fragment':
            f=r['result']['fragment']
            out.append(f"- {f['path']} | document_id={f['document_id']} | fragment_id={f['fragment_id']} | lines {f['start_line']}-{f['end_line']}\n  {f['text']}")
    out.append('Interpretation: literal grep reports matching lines; full-text totals count lexical hits, not necessarily exact identifiers; vector results are ranked candidates, not exhaustive coverage. Compare the quoted source fragments to distinguish exact identifiers from related concepts.')
    if status != 'returned':
        out.append('Limitation: the child stopped before explicitly finishing its research. Only observed results are reported; completeness of the assignment is not asserted.')
    return '\n'.join(out)
