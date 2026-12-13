"""Run or continue a durable task. Execute from repository root."""
import argparse
import asyncio
import os
import sys
from pathlib import Path
from harness.task import TaskStatus, TaskSpec, TaskState, TaskLimits
from harness.state_store import StateStore, BudgetExceededError
from harness.budget import BudgetManager
from harness.integrated import build
from harness.completion import finalize

async def run(args):
    from dotenv import load_dotenv
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
    from langchain_core.messages import HumanMessage
    load_dotenv()
    root=Path.cwd().resolve(); folder=root/'artifacts'; folder.mkdir(exist_ok=True)
    store=StateStore(folder/'tasks.sqlite3')
    if args.command=='start':
        spec=TaskSpec.create(kind=args.kind,goal=args.goal,desired_result=args.result,limits=TaskLimits(working_context_tokens=args.context))
        s=store.create_task(TaskState(spec=spec)); print('TASK_ID:',s.spec.task_id,flush=True)
    else:
        s=store.load_task(args.task_id)
        if s.spec.root!=root: raise ValueError('Run from original task root')
    tid=s.spec.task_id
    if args.command=='status': print(s.model_dump_json(indent=2)); return
    if args.command=='resume':
        if not args.worker_stopped: raise ValueError('Confirm previous worker stopped')
        b=BudgetManager(store,tid); b.recover_model_reservations(); b.recover_actions()
    s=store.load_task(tid)
    if s.status!=TaskStatus.RUNNING: store.transition(tid,TaskStatus.RUNNING)
    config={'configurable':{'thread_id':s.spec.thread_id},'recursion_limit':300}
    try:
        import agent_app
        from langchain_mcp_adapters.client import MultiServerMCPClient
        import sys
        client=MultiServerMCPClient({'es':{'command':sys.executable,'args':[str(agent_app.WORKSPACE/'mcp_es_server.py')],'transport':'stdio','env':{**os.environ,'WORKSPACE':str(agent_app.WORKSPACE)}}})
        remote=await client.get_tools(); managed=agent_app.ManagedTools(remote)
        # Legacy tools use workspace-relative paths; task tools use repository-relative paths.
        legacy=[managed.wrap(t) for t in agent_app.file_tools+agent_app.skill_tools+remote if t.name not in ('cat','web_fetch')]
        async with AsyncSqliteSaver.from_conn_string(str(folder/'graph.sqlite3')) as cp:
            agent,hook=await build(store,tid,cp,legacy_tools=legacy)
            snap=await agent.aget_state(config)
            initial=None if snap.next else {'messages':[HumanMessage(content=s.spec.goal if not snap.values else 'Continue from durable progress; do not repeat completed work.')]}
            result=await agent.ainvoke(initial,config)
            print('HOOKS:',hook.events)
            message=result['messages'][-1]
            s=finalize(store,tid,message)
            print('STATUS:',s.status.value,'REASON:',s.stop_reason,flush=True)
            print(message.content,flush=True)
    except BudgetExceededError as exc:
        s=store.load_task(tid)
        if s.status==TaskStatus.RUNNING: s=store.transition(tid,TaskStatus.PAUSED,reason=str(exc))
        print('STATUS:',s.status.value,'REASON:',s.stop_reason,flush=True)
    except BaseException as exc:
        s=store.load_task(tid)
        if s.status==TaskStatus.RUNNING: store.transition(tid,TaskStatus.PAUSED,reason=type(exc).__name__)
        raise

def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    p=argparse.ArgumentParser(); sub=p.add_subparsers(dest='command',required=True)
    a=sub.add_parser('start'); a.add_argument('kind',choices=['local','web','mixed']); a.add_argument('goal'); a.add_argument('--result',required=True); a.add_argument('--context',type=int,default=32768)
    for name in ('resume','status'):
        a=sub.add_parser(name); a.add_argument('task_id'); a.add_argument('--worker-stopped',action='store_true')
    asyncio.run(run(p.parse_args()))
if __name__=='__main__': main()
