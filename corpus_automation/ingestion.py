"""Create or recover a single-file Lab03 task without resetting limits."""
import argparse
import json
from pathlib import Path
from corpus_automation.identity import ingestion_id
from hierarchical_retrieval.corpus import digest, source
from hierarchical_retrieval.ingest import MARK, run
from harness.task import TaskSpec, TaskState, TaskLimits, TaskStatus
from harness.state_store import StateStore, TaskNotFoundError


def prepare(root, path, content_hash, tokens=100000):
    root = root.resolve()
    tid = ingestion_id(path, content_hash)
    workspace = root / 'workspace'
    artifacts = root / 'artifacts'
    artifacts.mkdir(exist_ok=True)
    store = StateStore(artifacts / 'tasks.sqlite3')
    items = [{'path': path, 'hash': content_hash}]
    try:
        state = store.load_task(tid)
    except TaskNotFoundError:
        p = workspace / path
        catalog = json.loads((workspace/'catalog.json').read_text(encoding='utf-8-sig'))
        matches = [e for e in catalog if e.get('original_path','').replace('\\','/') == path and e['content_hash'] == content_hash]
        if len(matches) > 1:
            raise ValueError('Ambiguous existing document')
        if matches:
            source(workspace, matches[0])
        elif not p.resolve().is_relative_to(workspace/'input') or p.is_symlink() or digest(p.read_bytes()) != content_hash:
            raise ValueError('Input changed or escaped workspace')
        spec = TaskSpec(task_id=tid, thread_id=tid, root=root, kind='local', goal=MARK,
                        desired_result='All frozen documents organized and indexed', constraints=(json.dumps(items),),
                        limits=TaskLimits(working_context_tokens=32768,max_total_tokens=tokens,max_steps=300,max_tool_calls=900,tool_timeout_seconds=120,max_runtime_seconds=3600))
        state = store.create_task(TaskState(spec=spec))
    if state.spec.root != root or state.spec.goal != MARK or json.loads(state.spec.constraints[0]) != items:
        raise ValueError('Task identity conflict')
    return store, state


async def execute(path, content_hash, tokens=100000):
    from corpus_automation.move_journal import reconcile
    reconcile(Path.cwd().resolve(), path, content_hash)
    store, state = prepare(Path.cwd(), path, content_hash, tokens)
    tid = state.spec.task_id
    print('HARNESS_TASK:', tid, 'STATUS:', state.status.value, 'USAGE:', state.usage.model_dump_json(), flush=True)
    if state.status != TaskStatus.COMPLETED:
        await run(argparse.Namespace(command='resume',task_id=tid,worker_stopped=True,tokens=None,steps=None,tools=None,runtime=None))
    state = store.load_task(tid)
    return {'task_id':tid,'status':state.status.value,'document_ids':state.progress.completed_items,'reason':state.stop_reason}
