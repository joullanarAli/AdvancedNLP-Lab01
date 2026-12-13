"""Persist final responses and check minimum research coverage before completion."""
import hashlib
import re
from harness.research_phase import verified_sources
from harness.grounding import control_facts, control_issues
from harness.artifacts import ArtifactStore
from harness.task import TaskStatus, TaskKind


def citation_issues(state, text):
    evidence = {f'E{i}': e for i,e in enumerate(state.progress.evidence,1) if e.source_kind == TaskKind.WEB}
    refs = set(re.findall(r'\[(E\d+)\]', text))
    issues = []
    if refs - evidence.keys():
        issues.append('Unknown evidence citations')
    cited = set()
    for key in refs & evidence.keys():
        e = evidence[key]
        if not any(line.strip().startswith(f'[{key}] ') and e.source_ref in line.split() for line in text.splitlines()):
            issues.append('Missing exact bibliography URL for '+key)
        elif len(re.findall(r'\['+key+r'\]', text)) < 2:
            issues.append('No body citation for '+key)
        else:
            from harness.research_phase import source_identity
            cited.add(source_identity(e.source_ref))
    if len(cited) < 5:
        issues.append('Fewer than five cited source identities')
    return issues


def finalize(store, task_id, message):
    s = store.load_task(task_id)
    if s.status != TaskStatus.RUNNING:
        return s
    content = getattr(message, 'content', '')
    text = content.strip() if isinstance(content, str) else ''
    metadata = getattr(message, 'response_metadata', {}) or {}
    usage = getattr(message, 'usage_metadata', {}) or {}
    issues = []
    if not text or getattr(message, 'tool_calls', []) or getattr(message, 'invalid_tool_calls', []):
        issues.append('Missing final textual response')
    if metadata.get('finish_reason') in ('length', 'max_tokens', 'content_filter') or usage.get('output_tokens', 0) >= s.spec.limits.output_reserve_tokens:
        issues.append('Possibly truncated response')
    local = [e for e in s.progress.evidence if e.source_kind == TaskKind.LOCAL]
    web = [e for e in s.progress.evidence if e.source_kind == TaskKind.WEB]
    if s.spec.kind in (TaskKind.LOCAL, TaskKind.MIXED):
        if not local:
            issues.append('No local evidence')
        if 'five CONTROL facts' in s.spec.goal:
            issues.extend(control_issues(text, control_facts(local)))
            for name in ('evaluation_protocol.md', 'ranking_limitations.md'):
                if not any(e.source_ref.endswith(name) and e.end_line > e.start_line for e in local):
                    issues.append('Missing substantive reading of '+name)
    if s.spec.kind in (TaskKind.WEB, TaskKind.MIXED):
        if len(set(s.progress.search_queries)) < 2:
            issues.append('Fewer than two discovery queries')
        if len({r.content_hash for r in s.progress.url_queue if r.status.value == 'done' and r.content_hash}) < 5:
            issues.append('Fewer than five distinct fetched sources')
        if len(verified_sources(s)) < 5:
            issues.append('Fewer than five independent verified web sources')
        issues.extend(citation_issues(s, text))
    if text:
        artifacts = ArtifactStore(s.spec.root, task_id)
        aid = artifacts.put('report:'+hashlib.sha256(text.encode()).hexdigest(), 'candidate_report', text)
        if aid not in s.progress.artifact_ids:
            s.progress.artifact_ids.append(aid)
        s.progress.summary = text
    s.progress.completion_criteria = issues or ['Minimum structural coverage passed; human review of claims required']
    store.save_task(s, event_type='report_review')
    return store.transition(task_id, TaskStatus.PAUSED, reason='; '.join(issues) if issues else 'Candidate report saved; review claim accuracy before completion')


def finalize_checks_for_approval(s, text):
    issues = []
    if not text.strip():
        issues.append('Empty report')
    if s.spec.kind in (TaskKind.LOCAL, TaskKind.MIXED):
        local = [e for e in s.progress.evidence if e.source_kind == TaskKind.LOCAL]
        if not local:
            issues.append('No local evidence')
        if 'five CONTROL facts' in s.spec.goal:
            issues.extend(control_issues(text, control_facts(local)))
            for name in ('evaluation_protocol.md', 'ranking_limitations.md'):
                if not any(e.source_ref.endswith(name) and e.end_line > e.start_line for e in local):
                    issues.append('Missing substantive reading of '+name)
    if s.spec.kind in (TaskKind.WEB, TaskKind.MIXED):
        if len(set(s.progress.search_queries)) < 2 or len(verified_sources(s)) < 5:
            issues.append('Insufficient verified web coverage')
        issues.extend(citation_issues(s, text))
        artifacts = ArtifactStore(s.spec.root, s.spec.task_id)
        for e in s.progress.evidence:
            if e.source_kind == TaskKind.WEB:
                if artifacts.metadata(e.artifact_id)['digest'] != e.content_hash or not artifacts.search(e.artifact_id,e.quote,1):
                    issues.append('Evidence integrity failure: '+e.evidence_id)
    return issues
