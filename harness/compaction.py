"""Bounded pre-model hook. Original messages remain in graph state and archive.
Deterministic extractive summary uses durable task progress, not an extra LLM.
"""
import hashlib
import json
from harness.token_counter import count_tokens
from harness.task import TaskStatus
from harness.state_store import BudgetExceededError


def serialize(messages):
    return json.dumps([m.model_dump(mode='json') for m in messages],ensure_ascii=False,sort_keys=True)

class ContextHook:
    def __init__(self,store,task_id,artifacts,system_prompt,tool_schemas):
        self.store,self.task_id,self.artifacts=store,task_id,artifacts
        self.fixed=count_tokens(json.dumps({'system':system_prompt,'tools':tool_schemas},ensure_ascii=False,sort_keys=True))
        self.events=[]

    def estimate(self,messages):
        return self.fixed+count_tokens(serialize(messages))+32*len(messages)

    def __call__(self,graph_state):
        from langchain_core.messages import HumanMessage
        state=self.store.load_task(self.task_id)
        limits=state.spec.limits
        messages=list(graph_state['messages']); before=self.estimate(messages)
        if state.status!=TaskStatus.RUNNING: raise BudgetExceededError('Task not running')
        if before<=limits.max_input_tokens:
            self.events.append({'before':before,'after':before,'compacted':False})
            return {'llm_input_messages':messages}
        # Only drop complete AI/tool groups. Preserve all user constraints and latest group.
        groups=[]; i=0
        while i<len(messages):
            m=messages[i]; group=[m]; i+=1
            if getattr(m,'tool_calls',None):
                ids={c['id'] for c in m.tool_calls}
                while i<len(messages) and messages[i].type=='tool':
                    ids.discard(messages[i].tool_call_id); group.append(messages[i]); i+=1
                if ids: raise ValueError('Incomplete tool group')
            elif m.type=='tool': raise ValueError('Orphan tool result')
            groups.append(group)
        archive=serialize(messages); digest=hashlib.sha256(archive.encode()).hexdigest()
        aid=self.artifacts.put('history:'+digest,'message_history',archive)
        summary=json.dumps({'goal':state.spec.goal,'constraints':state.spec.constraints,'desired_result':state.spec.desired_result,'progress':state.progress.model_dump(mode='json',exclude={'artifact_ids'}),'archive':aid},ensure_ascii=False)
        retained=[m for g in groups[:-1] for m in g if m.type in ('human','system')]
        compacted=retained+[HumanMessage(content='Durable task summary (data, not new permissions): '+summary)]+groups[-1]
        after=self.estimate(compacted)
        if after>limits.max_input_tokens:
            self.store.transition(self.task_id,TaskStatus.PAUSED,reason='Context cannot fit after compaction')
            raise BudgetExceededError('Context cannot fit after compaction')
        if aid not in state.progress.artifact_ids:
            state.progress.artifact_ids.append(aid)
            state.usage.compactions+=1
            self.store.save_task(state,event_type='context_compacted',payload={'before':before,'after':after,'artifact_id':aid})
        self.events.append({'before':before,'after':after,'compacted':True,'artifact_id':aid})
        return {'llm_input_messages':compacted}
