from test_documents import docs

def test_short_read(docs):
    r=docs.read('data/evaluation_protocol.md',1,40)
    assert r['clamped'] and r['end_line']==r['total_lines']
    assert len(docs.store.load_task(docs.task_id).progress.evidence)==1

def test_control_evidence_restart(docs):
    from harness.documents import Documents
    from harness.state_store import StateStore
    path='data/retrieval_experiments.md'
    hits=docs.search(path,'CONTROL')['hits']
    assert len(hits)==5
    for hit in hits:
        docs.read(path,hit['line'],hit['line'])
    restarted=Documents(docs.store,docs.task_id)
    for hit in hits:
        restarted.read(path,hit['line'],hit['line'])
    evidence=restarted.store.load_task(docs.task_id).progress.evidence
    assert len(evidence)==5
    assert {e.start_page for e in evidence}=={1,130,260,390,520}
    assert all(e.quote.startswith('CONTROL-') for e in evidence)
