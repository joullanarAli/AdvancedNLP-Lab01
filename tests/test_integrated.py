import pytest
from harness.integrated import build
from harness.task import TaskSpec,TaskState,TaskStatus,TaskLimits
from harness.state_store import StateStore

@pytest.mark.asyncio
async def test_guarded_react(tmp_path):
    from langchain_core.messages import AIMessage,HumanMessage
    from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
    from langgraph.checkpoint.memory import MemorySaver
    class Model(FakeMessagesListChatModel):
        def bind_tools(self,tools,**kwargs): return self
    (tmp_path/'doc.txt').write_text('Verified fact',encoding='utf-8')
    spec=TaskSpec(kind='local',goal='Read fact',desired_result='Report',root=tmp_path,limits=TaskLimits(working_context_tokens=32768))
    store=StateStore(tmp_path/'state.sqlite'); store.create_task(TaskState(spec=spec)); store.transition(spec.task_id,TaskStatus.RUNNING)
    model=Model(responses=[AIMessage(content='',tool_calls=[{'name':'read_range','args':{'path':'doc.txt','start':1,'end':1},'id':'read1'}]),AIMessage(content='Verified fact')])
    agent,hook=await build(store,spec.task_id,MemorySaver(),model=model)
    result=await agent.ainvoke({'messages':[HumanMessage(content='Read fact')]},{'configurable':{'thread_id':spec.thread_id}})
    s=store.load_task(spec.task_id)
    assert result['messages'][-1].content=='Verified fact'
    assert s.usage.model_calls==2 and s.usage.tool_calls==1 and s.usage.reserved_tokens==0
    assert len(s.progress.processed_ranges)==1 and s.progress.artifact_ids
    assert len(hook.events)==2
