from harness.research_phase import source_identity, ready, verified_sources, synthesis_text
from harness.task import TaskSpec, TaskState, URLRecord, EvidenceRecord


def test_source_identity():
    assert source_identity('https://arxiv.org/abs/2310.08560v2') == source_identity('https://ar5iv.labs.arxiv.org/html/2310.08560')


def test_verified_threshold(tmp_path):
    s=TaskState(spec=TaskSpec(kind='web',goal='Research',desired_result='Report',root=tmp_path))
    s.progress.search_queries=['first','second']
    urls=['https://arxiv.org/abs/2310.08560','https://ar5iv.labs.arxiv.org/html/2310.08560']+[f'https://example.org/{i}' for i in range(4)]
    for i,url in enumerate(urls):
        digest=f'{i:064x}'
        s.progress.url_queue.append(URLRecord(url=url,discovered_from='first',status='done',content_hash=digest,artifact_id=str(i)))
        s.progress.evidence.append(EvidenceRecord(source_kind='web',source_ref=url,claim='claim',quote='quote',content_hash=digest,artifact_id=str(i)))
        assert ready(s)==(i==5)
    assert len(verified_sources(s))==5
    assert 'quote' in synthesis_text(s)
    s.progress.evidence.pop()
    assert not ready(s)


def test_local_synthesis_threshold(tmp_path):
    import json
    s = TaskState(spec=TaskSpec(kind='local', goal='Find five CONTROL facts', desired_result='Report', root=tmp_path))
    def add(name, quote, start=1, end=2):
        s.progress.evidence.append(EvidenceRecord(source_kind='local', source_ref=name, claim='read', quote=quote, document_id=name, content_hash='a'*64, start_line=start, end_line=end))
    for i, key in enumerate('ABCDE'):
        add('retrieval_experiments.md', f'CONTROL-{key}: fact {key}.', i+1, i+1)
    assert not ready(s)
    add('evaluation_protocol.md', 'Protocol\nUse held-out queries.')
    assert not ready(s)
    add('ranking_limitations.md', 'Limitations\nBM25 depends on lexical overlap.')
    assert ready(s)
    for i in range(50):
        add('retrieval_experiments.md', 'x'*10000, 100+i, 100+i)
    data = json.loads(synthesis_text(s))
    assert set(data['verified_control_facts']) == set('ABCDE')
    assert len(data['samples']) <= 8
    assert len(synthesis_text(s)) < 10000
