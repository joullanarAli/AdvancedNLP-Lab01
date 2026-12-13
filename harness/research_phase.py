"""Deterministic evidence coverage and bounded synthesis input."""
import re
import json
from harness.task import TaskKind
from harness.grounding import control_facts


def source_identity(url):
    match = re.match(r'https?://(?:arxiv\.org/(?:abs|pdf|html)|ar5iv\.labs\.arxiv\.org/html)/([^?#]+)', url)
    if match:
        return 'arxiv:' + re.sub(r'v\d+$', '', match.group(1).removesuffix('.pdf'))
    return url.split('#')[0].rstrip('/')


def verified_sources(state):
    done = {r.url: r for r in state.progress.url_queue if r.status.value == 'done'}
    sources, hashes = set(), set()
    for e in state.progress.evidence:
        r = done.get(e.source_ref)
        if e.source_kind != TaskKind.WEB or not r or not e.quote.strip():
            continue
        if e.artifact_id != r.artifact_id or e.content_hash != r.content_hash:
            continue
        if e.content_hash in hashes:
            continue
        hashes.add(e.content_hash)
        sources.add(source_identity(r.final_url or r.url))
    return sources


def ready(state):
    if state.spec.kind == TaskKind.LOCAL and 'five CONTROL facts' in state.spec.goal:
        local = [e for e in state.progress.evidence if e.source_kind == TaskKind.LOCAL]
        return set(control_facts(local)) == set('ABCDE') and all(
            any(e.source_ref.endswith(name) and e.end_line > e.start_line for e in local)
            for name in ('evaluation_protocol.md', 'ranking_limitations.md'))
    return state.spec.kind == TaskKind.WEB and len(set(state.progress.search_queries)) >= 2 and len(verified_sources(state)) >= 5


def synthesis_text(state):
    if state.spec.kind == TaskKind.LOCAL:
        local = [e for e in state.progress.evidence if e.source_kind == TaskKind.LOCAL]
        samples = []
        seen = set()
        for e in sorted(local, key=lambda e: (not e.source_ref.endswith(('evaluation_protocol.md', 'ranking_limitations.md')), e.start_line)):
            if not e.source_ref.endswith(('retrieval_experiments.md', 'evaluation_protocol.md', 'ranking_limitations.md')):
                continue
            key = (e.source_ref, e.start_line, e.end_line)
            if key in seen or len(samples) >= 8:
                continue
            seen.add(key)
            samples.append({'path': e.source_ref, 'start_line': e.start_line, 'end_line': e.end_line,
                            'passage_prefix': e.quote[:450]})
        return json.dumps({'goal': state.spec.goal, 'constraints': state.spec.constraints,
            'desired_result': state.spec.desired_result, 'verified_control_facts': control_facts(local),
            'samples': samples, 'evidence_count': len(local),
            'coverage': [r.model_dump(mode='json', include={'path','start_line','end_line','start_page','end_page'}) for r in state.progress.processed_ranges[-20:]],
            'note': 'Samples and coverage list are bounded; full evidence remains persisted. Do not claim exhaustive reading.'}, ensure_ascii=False)
    return json.dumps({'goal':state.spec.goal, 'constraints':state.spec.constraints,
        'desired_result':state.spec.desired_result,
        'queries':state.progress.search_queries,
        'queue_counts':{status:sum(r.status.value==status for r in state.progress.url_queue) for status in ('pending','done','skipped','error','running')},
        'omissions':[{'url':r.url,'reason':r.rejection_reason or r.error} for r in state.progress.url_queue if r.status.value in ('skipped','error')],
        'evidence':[{'citation':f'E{i}', 'url':e.source_ref,'quote':e.quote,'claim':e.claim} for i,e in enumerate(state.progress.evidence,1) if e.source_kind==TaskKind.WEB]},ensure_ascii=False)
