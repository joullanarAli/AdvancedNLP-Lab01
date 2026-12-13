import pytest
from concurrent.futures import ThreadPoolExecutor
from harness.task import TaskSpec, TaskKind, TaskLimits, TaskState, TaskStatus
from harness.state_store import StateStore, StateStoreError, BudgetExceededError, OperationConflictError
from harness.budget import BudgetManager

@pytest.fixture
def budget(tmp_path):
    store = StateStore(tmp_path / 'budget.sqlite')
    spec = TaskSpec.create(kind=TaskKind.LOCAL, goal='Test budget', desired_result='Evidence',
        limits=TaskLimits(max_total_tokens=1000, working_context_tokens=1000,
                          output_reserve_tokens=100, estimation_margin_tokens=50))
    store.create_task(TaskState(spec=spec))
    store.transition(spec.task_id, TaskStatus.RUNNING)
    return BudgetManager(store, spec.task_id)

def state(b):
    return b.store.load_task(b.task_id)

def test_reserve_and_reconcile(budget):
    b = budget
    assert b.reserve_model_call('a', input_tokens=350)['created']
    assert state(b).usage.reserved_tokens == 500
    assert b.get_remaining_tokens() == 500
    b.reconcile_model_call('a', input_tokens=300, output_tokens=80)
    assert state(b).usage.total_tokens == 380
    assert state(b).usage.reserved_tokens == 0
    assert b.get_remaining_tokens() == 620

def test_duplicate(budget):
    b = budget
    b.reserve_model_call('a', input_tokens=350)
    assert not b.reserve_model_call('a', input_tokens=350)['created']
    with pytest.raises(OperationConflictError):
        b.reserve_model_call('a', input_tokens=351)
    b.reconcile_model_call('a', input_tokens=300, output_tokens=80)
    before = state(b)
    b.reconcile_model_call('a', input_tokens=300, output_tokens=80)
    assert state(b) == before
    with pytest.raises(OperationConflictError):
        b.reconcile_model_call('a', input_tokens=301, output_tokens=80)

def test_denial_persists_pause(budget):
    b = budget
    b.reserve_model_call('a', input_tokens=450)
    with pytest.raises(BudgetExceededError):
        b.reserve_model_call('b', input_tokens=350)
    assert state(b).status == TaskStatus.PAUSED
    assert state(b).usage.reserved_tokens == 600
    assert b.store.get_operation(b.task_id, 'b') is None

def test_context_denial(budget):
    with pytest.raises(BudgetExceededError, match='context'):
        budget.reserve_model_call('a', input_tokens=851)
    assert state(budget).status == TaskStatus.RUNNING
    assert state(budget).usage.model_calls == 0

@pytest.mark.parametrize('known', [True, False])
def test_failure(budget, known):
    b = budget
    b.reserve_model_call('a', input_tokens=350, compaction=True)
    b.reconcile_model_call('a', error='timeout', **({'input_tokens':300,'output_tokens':20} if known else {}))
    u = state(b).usage
    assert u.total_tokens == (320 if known else 500)
    assert u.failed_model_calls == u.compaction_calls == u.model_calls == 1
    assert u.reserved_tokens == 0

def test_recovery(budget):
    b = budget
    b.reserve_model_call('a', input_tokens=350)
    reopened = BudgetManager(StateStore(b.store.db_path), b.task_id)
    assert state(reopened).usage.reserved_tokens == 500
    assert len(reopened.recover_model_reservations()) == 1
    assert reopened.recover_model_reservations() == []
    assert state(reopened).usage.estimated_tokens == 500
    assert state(reopened).usage.reserved_tokens == 0

def test_overrun(budget):
    b = budget
    b.reserve_model_call('a', input_tokens=350)
    b.reconcile_model_call('a', input_tokens=1000, output_tokens=100)
    assert state(b).usage.total_tokens == 1100
    assert state(b).status == TaskStatus.PAUSED
    assert b.get_remaining_tokens() == 0

def test_bypass_rejected(budget):
    b = budget
    b.reserve_model_call('a', input_tokens=350)
    s = state(b)
    s.usage.reserved_tokens = 0
    with pytest.raises(StateStoreError):
        b.store.save_task(s)
    with pytest.raises(StateStoreError):
        b.store.finish_operation(b.task_id, 'a')
    with pytest.raises(StateStoreError):
        b.store.begin_operation(b.task_id, 'b', 'budget_model_call', {})
    with pytest.raises(StateStoreError):
        b.store.transition(b.task_id, TaskStatus.COMPLETED)
    assert state(b).usage.reserved_tokens == 500

@pytest.mark.parametrize('reconcile', [False, True])
def test_atomic_rollback(budget, monkeypatch, reconcile):
    b = budget
    if reconcile:
        b.reserve_model_call('a', input_tokens=350)
    before = state(b)
    op = b.store.get_operation(b.task_id, 'a')
    def fail(*args, **kwargs):
        raise RuntimeError('event failure')
    monkeypatch.setattr(b.store, '_append_event', fail)
    with pytest.raises(RuntimeError):
        if reconcile:
            b.reconcile_model_call('a', input_tokens=300, output_tokens=80)
        else:
            b.reserve_model_call('a', input_tokens=350)
    assert state(b) == before
    assert b.store.get_operation(b.task_id, 'a') == op

def test_concurrent_reservations(budget):
    b = budget
    def reserve(key):
        try:
            return b.reserve_model_call(key, input_tokens=450)['created']
        except BudgetExceededError:
            return False
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(reserve, ['a','b'])) == [False, True]
    assert state(b).usage.reserved_tokens == 600

@pytest.mark.parametrize('value', [-1, True, 1.5, '10'])
def test_invalid_input(budget, value):
    with pytest.raises(ValueError):
        budget.reserve_model_call('a', input_tokens=value)
    assert state(budget).usage.model_calls == 0

@pytest.mark.parametrize('kind,field,limit', [
    ('step','steps','max_steps'), ('tool','tool_calls','max_tool_calls'),
    ('search','search_requests','max_search_requests'), ('http','http_requests','max_http_requests')])
def test_action_limit(tmp_path, kind, field, limit):
    store = StateStore(tmp_path / 'actions.sqlite')
    spec = TaskSpec.create(kind=TaskKind.MIXED, goal='Test', desired_result='Result',
                           limits=TaskLimits(**{limit: 1}))
    store.create_task(TaskState(spec=spec))
    store.transition(spec.task_id, TaskStatus.RUNNING)
    assert store.begin_action(spec.task_id, 'a', kind, {})['created']
    assert not store.begin_action(spec.task_id, 'a', kind, {})['created']
    store.finish_action(spec.task_id, 'a')
    with pytest.raises(BudgetExceededError):
        store.begin_action(spec.task_id, 'b', kind, {})
    saved = store.load_task(spec.task_id)
    assert getattr(saved.usage, field) == 1
    assert saved.status == TaskStatus.PAUSED
    assert store.get_operation(spec.task_id, 'b') is None


def test_action_failure_and_recovery(budget):
    b = budget
    b.begin_tool_call('a', 'cat')
    b.begin_http_request('b', 'https://example.com')
    b.finish_action('a', error='timeout')
    b.finish_action('a', error='timeout')
    reopened = BudgetManager(StateStore(b.store.db_path), b.task_id)
    assert len(reopened.recover_actions()) == 1
    assert reopened.recover_actions() == []
    assert state(b).usage.failed_tool_calls == 1
    assert state(b).usage.tool_calls == state(b).usage.http_requests == 1


def test_action_bypass(budget):
    b = budget
    b.begin_step('a')
    with pytest.raises(StateStoreError):
        b.store.finish_operation(b.task_id, 'a')
    with pytest.raises(StateStoreError):
        b.store.begin_operation(b.task_id, 'b', 'budget_action_step', {})
    with pytest.raises(StateStoreError):
        b.store.transition(b.task_id, TaskStatus.COMPLETED)
    with pytest.raises(OperationConflictError):
        b.begin_tool_call('a', 'cat')


@pytest.mark.parametrize('finish', [False, True])
def test_action_rollback(budget, monkeypatch, finish):
    b = budget
    if finish:
        b.begin_tool_call('a', 'cat')
    before = state(b)
    op = b.store.get_operation(b.task_id, 'a')
    def fail(*args, **kwargs):
        raise RuntimeError('event failure')
    monkeypatch.setattr(b.store, '_append_event', fail)
    with pytest.raises(RuntimeError):
        if finish:
            b.finish_action('a', error='timeout')
        else:
            b.begin_tool_call('a', 'cat')
    assert state(b) == before
    assert b.store.get_operation(b.task_id, 'a') == op
