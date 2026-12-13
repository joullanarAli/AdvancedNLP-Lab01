import pytest
from harness.compaction import ContextHook
from harness.artifacts import ArtifactStore
from harness.task import TaskSpec,TaskState,TaskStatus
from harness.state_store import StateStore
from harness.state_store import BudgetExceededError


def test_automatic_compactions(tmp_path):
    from langchain_core.messages import AIMessage,HumanMessage
    from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
    from langchain_core.tools import tool
    from langgraph.prebuilt import create_react_agent
    class Model(FakeMessagesListChatModel):
        def bind_tools(self,tools,**kwargs): return self
    @tool
    def read_chunk(n:int)->str:
        """Return a synthetic chunk."""
        return 'x'*5000
    spec=TaskSpec(kind='local',goal='Compare retrieval',desired_result='Report',root=tmp_path,constraints=('Retain control facts',))
    store=StateStore(tmp_path/'state.sqlite'); state=TaskState(spec=spec)
    state.progress.summary='CONTROL-A CONTROL-B CONTROL-C CONTROL-D CONTROL-E'
    store.create_task(state); store.transition(spec.task_id,TaskStatus.RUNNING)
    artifacts=ArtifactStore(tmp_path,spec.task_id)
    hook=ContextHook(store,spec.task_id,artifacts,'',[read_chunk.args_schema.model_json_schema()])
    responses=[AIMessage(content='',tool_calls=[{'name':'read_chunk','args':{'n':i},'id':f'call{i}'}]) for i in range(5)]+[AIMessage(content='Done')]
    agent=create_react_agent(Model(responses=responses),[read_chunk],pre_model_hook=hook,version='v2')
    result=agent.invoke({'messages':[HumanMessage(content='Compare retrieval')]})
    assert result['messages'][-1].content=='Done'
    assert sum(e['compacted'] for e in hook.events)>=2
    assert all(e['after']<=spec.limits.max_input_tokens for e in hook.events)
    assert store.load_task(spec.task_id).usage.compactions>=2
    print(hook.events)
