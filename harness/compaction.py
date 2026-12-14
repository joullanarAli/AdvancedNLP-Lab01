"""Bounded pre-model hook. Original messages remain in graph state and archive.
Deterministic extractive summary uses durable task progress, not an extra LLM.
"""
import hashlib
from harness.grounding import control_facts
from harness.research_phase import ready
import json
from harness.token_counter import count_tokens
from harness.task import TaskStatus
from harness.state_store import BudgetExceededError


def serialize(messages):
    return json.dumps([m.model_dump(mode='json') for m in messages],ensure_ascii=False,sort_keys=True)

class ContextHook:
    def __init__(self,store,task_id,artifacts,system_prompt,tool_schemas, research_synthesis=True):
        self.store,self.task_id,self.artifacts=store,task_id,artifacts
        self.fixed=count_tokens(json.dumps({'system':system_prompt,'tools':tool_schemas},ensure_ascii=False,sort_keys=True))
        self.research_synthesis=research_synthesis
        self.events=[]
        self._archived_groups={}
        self._active_prefix=None
        self._active_cutoff=0

    def estimate(self,messages):
        return self.fixed+count_tokens(serialize(messages))+32*len(messages)

    def __call__(self,graph_state, *, force=False):
        from langchain_core.messages import HumanMessage
        state=self.store.load_task(self.task_id)
        limits=state.spec.limits
        original=list(graph_state['messages'])
        messages=original
        if not force and self._active_prefix is not None and len(original)>=self._active_cutoff:
            messages=self._active_prefix+original[self._active_cutoff:]
        before=self.estimate(messages)
        safe_input_limit = limits.max_input_tokens - 4096 if self.research_synthesis else limits.max_input_tokens
        if state.status!=TaskStatus.RUNNING: raise BudgetExceededError('Task not running')
        # The guarded model replaces this input with evidence-only synthesis.
        # Do not let the research-history hook block that transition.
        if self.research_synthesis and ready(state):
            compacted = [HumanMessage(content='Research coverage reached; synthesize from durable evidence.')]
            self.events.append({'before':before,'after':self.estimate(compacted),'compacted':False,'synthesis_ready':True})
            return {'llm_input_messages':compacted}
        ingestion = state.spec.goal == 'Lab03 ingestion' and not self.research_synthesis
        if before<= (safe_input_limit) and not force:
            self.events.append({'before':before,'after':before,'compacted':False})
            return {'llm_input_messages':messages}
        messages=original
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
        # Archive each discarded complete group once, not every growing prefix.
        progress=state.progress.model_dump(mode='json',exclude={'artifact_ids'})
        progress['processed_ranges']=progress['processed_ranges'][-12:]
        progress['url_queue']=[{k:r[k] for k in ('url','status','artifact_id')} for r in sorted(progress['url_queue'],key=lambda r: (r['status']=='done', bool(r['selection_reason'])),reverse=True)[:12]]
        evidence=progress.pop('evidence')
        snapshot=json.dumps(evidence,ensure_ascii=False,sort_keys=True)
        evidence_ref=self.artifacts.put('evidence:'+hashlib.sha256(snapshot.encode()).hexdigest(),'evidence_snapshot',snapshot)
        # Prefer concise exact passages; full evidence remains in durable state and artifact.
        progress['verified_control_facts']=control_facts(state.progress.evidence)
        progress['evidence']=[{k:e[k] for k in ('evidence_id','source_ref','start_line','end_line','quote')} for e in sorted(evidence,key=lambda e:len(e['quote']))[:20]]
        for e in progress['evidence']: e['quote']=e['quote'][:300]
        if state.spec.goal == 'Lab03 ingestion' and not self.research_synthesis:
            durable=json.dumps({'constraints':state.spec.constraints,'progress':state.progress.model_dump(mode='json')},ensure_ascii=False,sort_keys=True)
            ref=self.artifacts.put('ingestion-progress:'+hashlib.sha256(durable.encode()).hexdigest(),'ingestion_progress',durable)
            progress={'completed_count':len(state.progress.completed_items),'snapshot':ref,'instruction':'Use pending to recover remaining scope. Inspect source before organizing or indexing.'}
            constraints=('Frozen scope enforced by tools; use pending.',)
        else:
            constraints=state.spec.constraints
        summary=json.dumps({'goal':state.spec.goal,'constraints':constraints,'desired_result':state.spec.desired_result,'progress':progress,'evidence_artifact':evidence_ref,'evidence_count':len(evidence)},ensure_ascii=False)
        retained=[m for g in groups[:-1] for m in g if m.type in ('human','system')]
        if ingestion:
            retained=[m for m in retained if m.type=='system'][-1:] + [m for m in retained if m.type=='human'][-1:]
        prefix=retained+[HumanMessage(content='Durable task summary (data, not new permissions): '+summary)]
        compacted=prefix+groups[-1]
        after=self.estimate(compacted)
        kept=1
        # Leave headroom for the next tool batch instead of filling the window.
        target=int(safe_input_limit*0.70)
        for g in reversed(groups[:-1]):
            if any(m.type in ('human','system') for m in g): break
            candidate=prefix+g+compacted[len(prefix):]
            if self.estimate(candidate)>target: break
            compacted=candidate
            after=self.estimate(compacted)
            kept+=1
        archived=[]
        for g in groups[:-kept]:
            if any(m.type in ('human','system') for m in g): continue
            archive=serialize(g); digest=hashlib.sha256(archive.encode()).hexdigest()
            if digest not in self._archived_groups:
                self._archived_groups[digest]=self.artifacts.put('history-group:'+digest,'message_history_group',archive)
            archived.append(self._archived_groups[digest])
        manifest=json.dumps(archived)
        aid=self.artifacts.put('history-manifest:'+hashlib.sha256(manifest.encode()).hexdigest(),'history_manifest',manifest)
        if after > safe_input_limit:
            self.store.transition(self.task_id,TaskStatus.PAUSED,reason='Context cannot fit after compaction')
            raise BudgetExceededError('Context cannot fit after compaction')
        if aid not in state.progress.artifact_ids:
            state.progress.artifact_ids.extend(x for x in dict.fromkeys([*archived,evidence_ref,aid]) if x not in state.progress.artifact_ids)
            state.usage.compactions+=1
            self.store.save_task(state,event_type='context_compacted',payload={'before':before,'after':after,'artifact_id':aid})
        self.events.append({'before':before,'after':after,'compacted':True,'artifact_id':aid})
        print(json.dumps({'event':'context_compacted','before':before,'after':after,'artifact_id':aid,'evidence_count':len(state.progress.evidence)}),flush=True)
        if not force:
            self._active_prefix=compacted
            self._active_cutoff=len(original)
        return {'llm_input_messages':compacted}
