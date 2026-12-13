import pytest
from test_documents import docs
from harness.completion import finalize, citation_issues
from harness.task import TaskStatus
from types import SimpleNamespace


def test_approval(docs):
    docs.read('data/evaluation_protocol.md',1,40)
    finalize(docs.store,docs.task_id,SimpleNamespace(content='Candidate'))
    s=docs.store.approve_report(docs.task_id,'Reviewed candidate','Human checked claims')
    assert s.status == TaskStatus.COMPLETED
    assert s.progress.summary == 'Reviewed candidate'
    assert s.usage.reserved_tokens == 0


def test_reject_empty(docs):
    finalize(docs.store,docs.task_id,SimpleNamespace(content='Candidate'))
    with pytest.raises(ValueError):
        docs.store.approve_report(docs.task_id,'','Reviewed')
    assert docs.store.load_task(docs.task_id).status == TaskStatus.PAUSED
