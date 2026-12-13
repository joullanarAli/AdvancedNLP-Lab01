import pytest
from harness.documents import Documents
from harness.task import TaskSpec,TaskState,TaskStatus
from harness.state_store import StateStore
from scripts.generate_lab02_documents import generate

@pytest.fixture
def docs(tmp_path):
    generate(tmp_path/'data')
    spec=TaskSpec(kind='local',goal='Compare retrieval',desired_result='Report',root=tmp_path)
    store=StateStore(tmp_path/'state.sqlite'); store.create_task(TaskState(spec=spec)); store.transition(spec.task_id,TaskStatus.RUNNING)
    return Documents(store,spec.task_id)

def test_pages(docs):
    for p in (1,130,260,390,520):
        r=docs.read('data/retrieval_experiments.md',p,p,pages=True)
        assert 'CONTROL-' in r['text'] and r['start_page']==p
    docs.read('data/retrieval_experiments.md',1,1,pages=True)
    assert len(docs.store.load_task(docs.task_id).progress.processed_ranges)==5

def test_search(docs):
    assert docs.search('data/retrieval_experiments.md','CONTROL-E')['hits'][0]['page']==520

def test_escape(docs):
    with pytest.raises(ValueError): docs.read('../secret',1,1)

def test_large_range(docs):
    with pytest.raises(ValueError): docs.read('data/retrieval_experiments.md',1,520,pages=True)
