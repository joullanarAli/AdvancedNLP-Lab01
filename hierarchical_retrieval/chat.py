"""Persistent CLI: python -m hierarchical_retrieval.chat start / resume TASK_ID / status TASK_ID."""
import argparse
import asyncio
import sys
import datetime
from pathlib import Path
from dotenv import load_dotenv
from langchain_core.messages import HumanMessage
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from harness.task import TaskSpec,TaskState,TaskLimits,TaskStatus
from harness.state_store import StateStore, BudgetExceededError
from harness.budget import BudgetManager
from .agents import retrieval_tools,make_agent
from .delegation import delegation_tool, deep_facts_tool
from .observations import Observations
from .deep_report import render_deep_report
from .exhaustive import exhaustive_tool, exhaustive_results_tool

async def run(args):
    root=Path.cwd().resolve(); load_dotenv(root/'.env'); folder=root/'artifacts'; folder.mkdir(exist_ok=True)
    store=StateStore(folder/'tasks.sqlite3')
    if args.command=='start':
        spec=TaskSpec.create(kind='local',goal='Lab03 conversational retrieval',desired_result='Evidence-grounded answers to user questions',limits=TaskLimits(working_context_tokens=32768,max_total_tokens=args.tokens,max_steps=150,max_tool_calls=400,tool_timeout_seconds=600,max_runtime_seconds=3600,max_tool_output_tokens=3500,max_step_output_tokens=7000))
        s=store.create_task(TaskState(spec=spec))
    else:
        s=store.load_task(args.task_id)
        if s.spec.goal!='Lab03 conversational retrieval' or s.spec.root!=root: raise ValueError('Wrong task or repository')
        if args.command=='status': print(s.model_dump_json(indent=2)); return
        if not args.worker_stopped: raise ValueError('Confirm previous worker stopped')
        b=BudgetManager(store,s.spec.task_id); b.recover_model_reservations(); b.recover_actions()
        if args.tokens is not None:
            s=store.increase_limits(s.spec.task_id,{'max_total_tokens':args.tokens},reason='Explicit CLI resume token increase')
    tid=s.spec.task_id; print('TASK_ID:',tid,flush=True)
    if store.load_task(tid).status!=TaskStatus.RUNNING: store.transition(tid,TaskStatus.RUNNING)
    try:
        async with AsyncSqliteSaver.from_conn_string(str(folder/'lab03_chat.sqlite3')) as cp:
            if args.command=='resume' and args.scan_id:
                # Explicit administrative recovery, independent of pending parent graph.
                result=await exhaustive_tool(store,tid,cp).ainvoke({'scan_id':args.scan_id,'fragment_budget':args.fragment_budget})
                print('ANSWER:',result,flush=True)
                print('USAGE:',store.load_task(tid).usage.model_dump_json(),flush=True)
                return
            tools=await retrieval_tools(store,tid)
            config={'configurable':{'thread_id':s.spec.thread_id},'recursion_limit':100}
            while True:
                agent,hook=await make_agent(store,tid,cp,tools+[delegation_tool(store,tid,cp,tools),exhaustive_tool(store,tid,cp),exhaustive_results_tool(store,tid),deep_facts_tool(store,tid)],'main')
                snap=await agent.aget_state(config)
                if snap.next:
                    print('Continuing pending checkpoint',flush=True); initial=None
                else:
                    try: question=input('You: ').strip()
                    except EOFError: break
                    if question.lower() in ('exit','quit'): break
                    if not question: continue
                    print('USER:',question,flush=True); initial={'messages':[HumanMessage(content=question)]}
                prior_decisions=set(store.load_task(tid).progress.decisions)
                result=await agent.ainvoke(initial,config)
                last=result['messages'][-1]
                answer=last.content
                if last.type=='tool' and last.name=='delegate_deep':
                    decisions=store.load_task(tid).progress.decisions
                    child=next((d.split(':',1)[1] for d in reversed(decisions) if d.startswith('deep_returned:') and d not in prior_decisions),None)
                    if child is not None:
                        status=next((d.rsplit(':',1)[1] for d in reversed(decisions) if d.startswith('deep_status:'+child+':')),'partial')
                        answer=render_deep_report(child,Observations(root,tid,child).rows(),status)
                if isinstance(answer,str) and '</think>' in answer: answer=answer.rsplit('</think>',1)[-1].strip()
                print('ANSWER:',answer,flush=True)
                print('HOOKS:',hook.events,flush=True)
                print('USAGE:',store.load_task(tid).usage.model_dump_json(),flush=True)
                if store.load_task(tid).status!=TaskStatus.RUNNING: break
    except BudgetExceededError as exc:
        print('PARTIAL:',store.load_task(tid).stop_reason or str(exc),flush=True)
        print('USAGE:',store.load_task(tid).usage.model_dump_json(),flush=True)
    finally:
        if store.load_task(tid).status==TaskStatus.RUNNING: store.transition(tid,TaskStatus.PAUSED,reason='Conversation stopped; resume to continue')
        print('STATUS:',store.load_task(tid).status.value,flush=True)

class Tee:
    def __init__(self, stream, log):
        self.stream, self.log = stream, log
    def write(self, text):
        self.stream.write(text)
        if not self.log.closed: self.log.write(text)
        self.flush()
        return len(text)
    def flush(self):
        self.stream.flush()
        if not self.log.closed: self.log.flush()
    def __getattr__(self, name):
        return getattr(self.stream, name)


def main():
    for stream in (sys.stdout,sys.stderr):
        if hasattr(stream,'reconfigure'): stream.reconfigure(encoding='utf-8',errors='backslashreplace')
    p=argparse.ArgumentParser(); sub=p.add_subparsers(dest='command',required=True)
    sub.add_parser('start').add_argument('--tokens',type=int,default=300000)
    for name in ('resume','status'):
        a=sub.add_parser(name); a.add_argument('task_id'); a.add_argument('--worker-stopped',action='store_true')
        a.add_argument('--tokens',type=int); a.add_argument('--scan-id'); a.add_argument('--fragment-budget',type=int,default=5)
    args = p.parse_args()
    if args.command == 'status':
        asyncio.run(run(args)); return
    folder = Path('traces'); folder.mkdir(exist_ok=True)
    path = folder / ('lab03_chat_' + datetime.datetime.now().strftime('%Y%m%d_%H%M%S_%f') + '.txt')
    print('TRACE:', path, flush=True)
    old = sys.stdout
    with path.open('w', encoding='utf-8', buffering=1) as log:
        sys.stdout = Tee(old, log)
        try: asyncio.run(run(args))
        finally: sys.stdout = old
if __name__=='__main__': main()
