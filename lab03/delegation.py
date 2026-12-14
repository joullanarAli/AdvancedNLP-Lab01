"""Blocking child graph with durable observations and shared parent budget."""
import json
import uuid
from langchain_core.messages import HumanMessage
from langchain_core.tools import StructuredTool
from harness.artifacts import ArtifactStore
from .agents import make_agent, retrieval_tools
from .observations import Observations, search_fact, unique_rows, compact_fact


def delegation_tool(store, tid, cp, retrieval):
    async def delegate_deep(assignment: str):
        """Delegate natural-language research. Returns verified source IDs and exact observed search statistics, not an unverified narrative."""
        if not assignment.strip(): raise ValueError('Empty assignment')
        s=store.load_task(tid); root=s.spec.root
        # Reuse an interrupted child with the identical assignment on checkpoint replay.
        prefix='deep_started:'
        pending=[d[len(prefix):].split(':',1) for d in s.progress.decisions if d.startswith(prefix)]
        child=next((c for c,a in reversed(pending) if a==assignment and 'deep_returned:'+c not in s.progress.decisions),None)
        if child is None:
            child=uuid.uuid4().hex
            s.progress.decisions.append(prefix+child+':'+assignment)
            store.save_task(s,event_type='deep_started')
        before=store.load_task(tid).usage.model_dump()
        obs=Observations(root,tid,child)
        print('DEEP TASK:',child,'ASSIGNMENT:',assignment,flush=True)
        try:
            tools=await retrieval_tools(store,tid,obs)
            # Fresh bounded research rounds retain a compact durable ledger instead
            # of repeatedly compacting the entire child conversation.
            for t in tools: t.return_direct=True
            answer='Research round limit reached'; status='partial'
            consecutive_stalls=0
            for round_no in range(18):
                rows=unique_rows(obs.rows())
                ledger=[]
                for r in rows:
                    if r['tool'].startswith('search_'): ledger.append(compact_fact(r))
                    elif r['tool']=='read_fragment':
                        f=r['result']['fragment']; ledger.append(dict(verified=f['fragment_id'],text=f['text'][:240],previous=r['result'].get('previous'),next=r['result'].get('next')))
                    else:
                        raw=r['result']; ledger.append(dict(tool=r['tool'],args=r['args'],result=str(raw)[:500]))
                context=assignment+'\nCompleted research ledger (do not repeat): '+json.dumps(ledger,ensure_ascii=False)+'\nChoose ONE new useful tool action, or finish with concise conclusions and open questions. Search page size is at most 2. Do not enumerate every lexical hit unless explicitly requested.'
                if consecutive_stalls:
                    context += '\nThe previous action produced no new observation. Choose a DIFFERENT unfinished method, scope, query or unread fragment from the assignment. Do not repeat completed ledger entries. If all requested work is done, finish now.'
                agent,hook=await make_agent(store,tid,cp,tools,'deep',custom_artifacts=False)
                config={'configurable':{'thread_id':child+'-round-'+uuid.uuid4().hex},'recursion_limit':8}
                result=await agent.ainvoke({'messages':[HumanMessage(content=context)]},config)
                last=result['messages'][-1]
                if last.type=='ai' and not last.tool_calls:
                    answer=last.content; status='returned'; break
                if len(unique_rows(obs.rows()))==len(rows):
                    consecutive_stalls += 1
                    print('DEEP STALL:', consecutive_stalls, 'round:', round_no+1, flush=True)
                    if consecutive_stalls >= 3:
                        answer='Three consecutive rounds without new verified observations'; break
                else:
                    consecutive_stalls=0
        except BaseException as exc:
            s=store.load_task(tid); s.progress.decisions.append('deep_interrupted:'+child+':'+type(exc).__name__); store.save_task(s,event_type='deep_interrupted'); raise
        if 'need more steps' in str(answer).lower(): status='partial'
        rows=unique_rows(obs.rows()); facts=[search_fact(r) for r in rows if r['tool'].startswith('search_')]
        evidence={r['result']['fragment']['fragment_id']:r['result']['fragment'] for r in rows if r['tool']=='read_fragment'}
        s=store.load_task(tid); after=s.usage.model_dump(); usage={k:after[k]-v for k,v in before.items()}
        record=dict(task_id=child,parent_task_id=tid,status=status,assignment=assignment,unverified_draft=answer,usage=usage,observations=rows,search_facts=facts,evidence=list(evidence.values()))
        aid=ArtifactStore(root,tid).put('deep:'+child+':'+uuid.uuid4().hex,'deep_result',json.dumps(record,ensure_ascii=False))
        s.progress.artifact_ids.append(aid); s.progress.decisions.append('deep_status:'+child+':'+status); s.progress.decisions.append('deep_returned:'+child); store.save_task(s,event_type='deep_returned')
        print('DEEP RESULT:',json.dumps(record,ensure_ascii=False),flush=True)
        # Do not transfer the model's unverified counts or fabricated citations.
        # Return compact factual summaries; full observations remain durable.
        compact=[]
        for f in facts:
            item={k:v for k,v in f.items() if k != 'hits'}
            item['hits']=[{k:v for k,v in h.items() if k != 'document_id' or 'fragment_id' not in h} for h in f['hits']]
            if len(json.dumps(compact+[item],ensure_ascii=False).encode())>2100: break
            compact.append(item)
        refs=list(evidence)
        return dict(task_id=child,status=status,artifact_id=aid,search_facts=compact,search_rounds=len(facts),facts_omitted=len(facts)-len(compact),verified_fragment_ids=refs[:8],evidence_omitted=max(0,len(refs)-8),limitations='Ranked results are not exhaustive. Draft is unverified; synthesize from actual observations and read cited fragments. Omitted observations are not negative evidence.')
    return StructuredTool.from_function(coroutine=delegate_deep, return_direct=True)


def deep_facts_tool(store,tid):
    def deep_facts(task_id:str,offset:int=0):
        """Read recorded search observations for a child of this parent, two per page."""
        from .coverage_tools import result_page
        rows=unique_rows(Observations(store.load_task(tid).spec.root,tid,task_id).rows())
        return result_page([compact_fact(r) for r in rows if r['tool'].startswith('search_')],offset,2)
    return StructuredTool.from_function(func=deep_facts)
