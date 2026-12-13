from types import SimpleNamespace
from test_documents import docs
from harness.completion import finalize
from harness.task import TaskStatus
from harness.artifacts import ArtifactStore


def test_missing_evidence(docs):
    s=finalize(docs.store,docs.task_id,SimpleNamespace(content='Candidate'))
    assert s.status == TaskStatus.PAUSED and 'No local evidence' in s.stop_reason
    assert s.progress.summary == 'Candidate'
    assert ArtifactStore(s.spec.root,s.spec.task_id).read(s.progress.artifact_ids[-1])['text']=='Candidate'


def test_truncated(docs):
    docs.read('data/evaluation_protocol.md',1,40)
    s=finalize(docs.store,docs.task_id,SimpleNamespace(content='Partial',response_metadata={'finish_reason':'length'}))
    assert 'truncated' in s.stop_reason


def test_candidate_review(docs):
    docs.read('data/evaluation_protocol.md',1,40)
    s=finalize(docs.store,docs.task_id,SimpleNamespace(content='Candidate with evidence'))
    assert s.status == TaskStatus.PAUSED and 'review claim accuracy' in s.stop_reason
