"""Explicit offline human approval; no LLM or network calls."""
import argparse
from pathlib import Path
from harness.state_store import StateStore
from harness.completion import finalize_checks_for_approval


def main():
    p=argparse.ArgumentParser()
    p.add_argument('task_id'); p.add_argument('--report', required=True)
    p.add_argument('--approve', action='store_true'); p.add_argument('--reason', default='')
    a=p.parse_args(); store=StateStore('artifacts/tasks.sqlite3')
    s=store.load_task(a.task_id)
    if s.spec.root != Path.cwd().resolve():
        raise ValueError('Run from original task root')
    report=Path(a.report).read_text(encoding='utf-8-sig')
    issues=finalize_checks_for_approval(s,report)
    if issues:
        print('\n'.join(issues)); raise SystemExit(1)
    print('Structural checks passed; semantic accuracy requires human review.')
    if a.approve:
        s=store.approve_report(a.task_id,report,a.reason)
        print('STATUS:',s.status.value)

if __name__=='__main__': main()
