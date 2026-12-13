import asyncio
import pytest
from harness.guardrails import ExecutionGuardrails, resolve_workspace_path
from harness.task import TaskSpec, TaskKind, TaskLimits, TaskState, TaskStatus
from harness.state_store import StateStore, BudgetExceededError
from harness.budget import BudgetManager


def make(tmp_path, **limits):
    store = StateStore(tmp_path/'guard.sqlite')
    spec = TaskSpec.create(kind=TaskKind.LOCAL, goal='test', desired_result='test', limits=TaskLimits(**limits))
    store.create_task(TaskState(spec=spec))
    store.transition(spec.task_id, TaskStatus.RUNNING)
    return BudgetManager(store, spec.task_id)

@pytest.mark.parametrize('path', ['../secret','a/../../secret','/tmp/secret','C:\\secret','C:secret','\\\\server\\share'])
def test_path_denied(tmp_path,path):
    with pytest.raises(ValueError): resolve_workspace_path(tmp_path,path)

def test_path_valid(tmp_path):
    assert resolve_workspace_path(tmp_path,'data/a.txt') == tmp_path/'data/a.txt'

def test_symlink(tmp_path):
    root=tmp_path/'root'; root.mkdir()
    try: (root/'escape').symlink_to(tmp_path, target_is_directory=True)
    except OSError: pytest.skip('Symlink permission unavailable')
    with pytest.raises(ValueError): resolve_workspace_path(root,'escape/secret')

def test_increase(tmp_path):
    b=make(tmp_path,max_steps=1)
    b.begin_step('a'); b.finish_action('a')
    with pytest.raises(BudgetExceededError): b.begin_step('b')
    s=b.store.increase_limits(b.task_id,{'max_steps':2},reason='User approved')
    assert s.usage.steps==1 and s.spec.limits.max_steps==2
    b.store.transition(b.task_id,TaskStatus.RUNNING)
    assert b.begin_step('b')['created']

def test_retry_timeout(tmp_path):
    b=make(tmp_path,tool_timeout_seconds=.01,max_retries=1,retry_backoff_seconds=0)
    async def slow(): await asyncio.sleep(1)
    with pytest.raises(TimeoutError): asyncio.run(ExecutionGuardrails(b).run_action('tool','x',{},slow,retry_safe=True))
    u=b.store.load_task(b.task_id).usage
    assert (u.tool_calls,u.failed_tool_calls,u.retries)==(2,2,1)

def test_deadline(tmp_path):
    b=make(tmp_path,max_runtime_seconds=.01)
    async def slow(): await asyncio.sleep(1)
    with pytest.raises(TimeoutError): asyncio.run(ExecutionGuardrails(b).run_action('tool','x',{},slow))
    assert b.store.load_task(b.task_id).status==TaskStatus.PAUSED

def test_redirect(tmp_path):
    b=make(tmp_path,max_redirects=1)
    for i in range(2):
        b.store.begin_action(b.task_id,str(i),'http',{'logical_key':'fetch','redirect':bool(i)})
        b.finish_action(str(i))
    with pytest.raises(BudgetExceededError): b.store.begin_action(b.task_id,'2','http',{'logical_key':'fetch','redirect':True})
    assert b.store.load_task(b.task_id).usage.http_requests==2
