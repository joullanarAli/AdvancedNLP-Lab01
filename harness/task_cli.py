"""Administrative task lifecycle CLI. Resume prepares state; agent runner is separate."""
import argparse
from pathlib import Path
from harness.task import TaskSpec,TaskState,TaskKind,TaskStatus,QueueStatus
from harness.state_store import StateStore
from harness.budget import BudgetManager
from harness.guardrails import resolve_workspace_path


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--db',default='artifacts/tasks.sqlite3')
    sub=p.add_subparsers(dest='command',required=True)
    start=sub.add_parser('start'); start.add_argument('kind',choices=['local','web','mixed']); start.add_argument('goal'); start.add_argument('--result',required=True)
    for name in ('status','pause','resume','cancel'):
        a=sub.add_parser(name); a.add_argument('task_id')
        if name!='status': a.add_argument('--worker-stopped',action='store_true',required=True,help='Confirm no active worker')
    args=p.parse_args(); store=StateStore(resolve_workspace_path(Path.cwd(),args.db))
    if args.command=='start':
        state=store.create_task(TaskState(spec=TaskSpec.create(kind=TaskKind(args.kind),goal=args.goal,desired_result=args.result)))
    else:
        state=store.load_task(args.task_id)
        if args.command!='status':
            b=BudgetManager(store,args.task_id); b.recover_model_reservations(); b.recover_actions()
            state=store.load_task(args.task_id)
            for r in state.progress.url_queue:
                if r.status==QueueStatus.RUNNING: r.status=QueueStatus.PENDING; r.error='Interrupted; outcome unknown'
            state=store.save_task(state)
            target={'pause':TaskStatus.PAUSED,'resume':TaskStatus.RUNNING,'cancel':TaskStatus.CANCELLED}[args.command]
            if state.status!=target: state=store.transition(args.task_id,target,reason=None if target==TaskStatus.RUNNING else 'User requested '+args.command)
    print(state.model_dump_json(indent=2))

if __name__=='__main__': main()
