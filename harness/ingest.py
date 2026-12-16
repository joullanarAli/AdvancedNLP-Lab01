"""Guarded Lab 1 ingestion agent, with frozen scope and durable Lab 2 progress."""
import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from hierarchical_retrieval.corpus import digest, source, layout
from harness.task import TaskSpec, TaskState, TaskLimits, TaskStatus
from harness.state_store import StateStore, BudgetExceededError
from harness.budget import BudgetManager

MARK = 'Lab03 ingestion'

def scope_files(workspace, folder, include_existing, catalog):
    p = Path(folder)
    if p.is_absolute() or '..' in p.parts or not p.parts or p.parts[0] != 'input':
        raise ValueError('Use a workspace-relative input folder')
    base = (workspace / p).resolve()
    if not base.is_relative_to(workspace / 'input') or not base.is_dir():
        raise ValueError('Invalid input folder')
    paths = [f for f in sorted(base.rglob('*')) if f.is_file() and not f.is_symlink() and f.resolve().is_relative_to(base) and f.suffix.lower() in ('.md','.txt')]
    result = [{'path': f.relative_to(workspace).as_posix(), 'hash': digest(f.read_bytes())} for f in paths]
    for e in catalog:
        if include_existing or e.get('original_path','').replace('\\','/').startswith(p.as_posix()+'/'):
            source(workspace,e)
            result.append({'path': e['current_path'], 'hash': e['content_hash'], 'id': e['document_id']})
    return result

class Scope:
    def __init__(self, workspace, items, catalog):
        self.workspace, self.items, self.catalog = workspace, items, catalog
    def entries(self):
        entries = self.catalog()
        out=[]
        for item in self.items:
            matches=[e for e in entries if e['content_hash']==item['hash'] and (e['document_id']==item.get('id') if item.get('id') else e.get('original_path','').replace('\\','/')==item['path'])]
            if len(matches)>1: raise ValueError('Ambiguous catalog entry')
            out.append((item,matches[0] if matches else None))
        return out
    def allowed(self,path):
        p=Path(path)
        if p.is_absolute() or '..' in p.parts: raise ValueError('Invalid path')
        target=(self.workspace/p).resolve()
        if not target.is_relative_to(self.workspace): raise ValueError('Outside workspace')
        if p.as_posix() not in {e['current_path'] if e else i['path'] for i,e in self.entries()}:
            raise ValueError('Outside frozen ingestion scope')
        return target

def reconcile_identity(store, tid, scope):
    """Resolve historical input-path evidence to catalog IDs without losing provenance."""
    state = store.load_task(tid)
    mapping = {("workspace/" + path, e['content_hash']): e['document_id']
               for i, e in scope.entries() if e
               for path in (i['path'], e['current_path'], e.get('original_path', i['path']).replace('\\', '/'))}
    changed = False
    for field, path_field in (('processed_ranges', 'path'), ('evidence', 'source_ref')):
        rows = getattr(state.progress, field)
        for n, row in enumerate(rows):
            doc_id = mapping.get((getattr(row, path_field), row.content_hash))
            if doc_id and row.document_id != doc_id:
                rows[n] = row.model_copy(update={'document_id': doc_id})
                changed = True
    if changed:
        store.save_task(state, event_type='ingestion_identity_reconciled')

async def run(args):
    from dotenv import load_dotenv
    from langchain_core.tools import StructuredTool
    from langchain_core.messages import HumanMessage
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
    from langchain_mcp_adapters.client import MultiServerMCPClient
    from harness.integrated import build
    from harness.documents import Documents
    import agent_app as legacy
    load_dotenv()
    root=Path.cwd().resolve(); workspace=legacy.WORKSPACE
    if workspace != root/'workspace': raise ValueError('Run from repository root with WORKSPACE=./workspace')
    folder=root/'artifacts'; folder.mkdir(exist_ok=True)
    store=StateStore(folder/'tasks.sqlite3')
    if args.command=='start':
        items=scope_files(workspace,args.folder,args.include_existing,legacy.read_catalog())
        if not items: raise ValueError('No documents in scope')
        spec=TaskSpec.create(kind='local',goal=MARK,desired_result='All frozen documents organized and indexed',constraints=(json.dumps(items),),limits=TaskLimits(working_context_tokens=32768,max_total_tokens=args.tokens,max_steps=300,max_tool_calls=900,tool_timeout_seconds=120,max_runtime_seconds=3600))
        s=store.create_task(TaskState(spec=spec)); print('TASK_ID:',s.spec.task_id,flush=True)
    else:
        s=store.load_task(args.task_id)
        if s.spec.goal!=MARK or s.spec.root!=root: raise ValueError('Not an ingestion task in this root')
        if args.command=='status': print(s.model_dump_json(indent=2)); return
        if not args.worker_stopped: raise ValueError('Confirm previous worker stopped')
        b=BudgetManager(store,s.spec.task_id); b.recover_model_reservations(); b.recover_actions()
        requested = {
            "max_total_tokens": args.tokens,
            "max_steps": args.steps,
            "max_tool_calls": args.tools,
            "max_runtime_seconds": args.runtime,
        }
        s = store.load_task(s.spec.task_id)
        current = s.spec.limits.model_dump()

        changes = {}
        for key, value in requested.items():
            if value is None:
                continue

            if value < current[key]:
                raise ValueError(
                    f"Cannot decrease {key}: "
                    f"current={current[key]}, requested={value}"
                )
            if value > current[key]:
                changes[key] = value
        print("CURRENT LIMITS:", current, flush=True)
        print("LIMIT INCREASES:", changes, flush=True)

        if changes:
            s = store.increase_limits(
                s.spec.task_id,
                changes,
                reason="Operator authorized ingestion continuation",
            )
    tid=s.spec.task_id
    scope=Scope(workspace,json.loads(s.spec.constraints[0]),legacy.read_catalog)
    if s.status==TaskStatus.COMPLETED: print("Already completed",flush=True); return
    if s.status!=TaskStatus.RUNNING: store.transition(tid,TaskStatus.RUNNING)
    reconcile_identity(store,tid,scope)
    def identity(path, content_hash):
        for i,e in scope.entries():
            if e and content_hash == e['content_hash'] and path in ('workspace/'+i['path'],'workspace/'+e['current_path']):
                return e['document_id']
        return None
    docs=Documents(store,tid,identity_resolver=identity)
    try:
        client=MultiServerMCPClient({'es':{'command':sys.executable,'args':[str(workspace/'mcp_es_server.py')],'transport':'stdio','env':{**os.environ,'WORKSPACE':str(workspace),'LAB03_ENABLE_INDEXING':'1','ELASTIC_INDEX':'lab03_legacy_excerpts'}}})
        remote=await client.get_tools(); managed=legacy.ManagedTools(remote)
        move=managed.wrap(next(t for t in legacy.file_tools if t.name=='move'))
        index=managed.wrap(next(t for t in remote if t.name=='index_hierarchy'))
        active = {"item": None}
        async def pending(offset:int=0):
            """Return one next pending document; offset is zero based. Prefer inspected work."""
            if offset<0: raise ValueError('Negative offset')
            state=store.load_task(tid)
            done=set(state.progress.completed_items)
            inspected={(r.path,r.content_hash) for r in state.progress.processed_ranges}
            rows=[]
            for i,e in scope.entries():
                if active["item"] is not None and i != active["item"]: continue
                if e and e['document_id'] in done: continue
                path=e['current_path'] if e else i['path']
                seen=any(("workspace/"+p,i['hash']) in inspected for p in (i['path'],path))
                rows.append((0 if seen and e else 1 if seen else 2, {'path':path,'document_id':e['document_id'] if e else None}))
            rows.sort(key=lambda x:x[0])
            return {'remaining':len(rows),'items':[r for _,r in rows[offset:offset+1]],'next_offset':offset+1 if offset+1<len(rows) else None}
        async def inspect_document(file:str,start:int=1,end:int=18):
            """Read exact source lines within the frozen ingestion scope."""
            p=scope.allowed(file)
            if not any(i == active["item"] and file == (e["current_path"] if e else i["path"]) for i,e in scope.entries()): raise ValueError("Not current document")
            # Keep short source passages inline, within the conservative byte budget.
            if end < start or end-start >= 100: raise ValueError('Invalid range')
            lines=p.read_text(encoding='utf-8-sig').splitlines()
            while end > start and len(json.dumps('\n'.join(lines[start-1:end]),ensure_ascii=True).encode()) > 850:
                end -= 1
            result=docs.read(p.relative_to(root).as_posix(),start,end)
            if result['total_lines']==0:
                state=store.load_task(tid)
                marker='empty-inspected:'+result['path']+':'+result['content_hash']
                if marker not in state.progress.decisions:
                    state.progress.decisions.append(marker); store.save_task(state,event_type='empty_document_inspected')
            return {'text':result['text'], 'total_lines':result['total_lines'], 'start':start, 'end':result.get('end_line',0)}
        async def organize(file:str,destination:str,classification_confidence:str,classification_reason:str):
            """Move an inspected input using the original Lab 1 organizer and catalog."""
            p=scope.allowed(file)
            if not any(i == active["item"] and file == (e["current_path"] if e else i["path"]) for i,e in scope.entries()): raise ValueError("Not current document")
            dest=Path(destination)
            if not p.is_relative_to(workspace/'input') or dest.is_absolute() or '..' in dest.parts or len(dest.parts)<3 or dest.parts[0]!='data' or dest.name!=p.name or not (workspace/dest).resolve().is_relative_to(workspace/'data'):
                raise ValueError('Invalid move scope or destination')
            if not classification_reason.strip() or classification_confidence not in ('high','medium','low'): raise ValueError('Classification required')
            progress=store.load_task(tid).progress
            rel=p.relative_to(root).as_posix()
            h=digest(p.read_bytes())
            if not any(r.path==rel and r.content_hash==h for r in progress.processed_ranges) and "empty-inspected:"+rel+":"+h not in progress.decisions: raise ValueError("Inspect document first")
            journal = None
            if tid.startswith('lab04-ingest-'):
                from corpus_automation.move_journal import intent
                journal = intent(root,file,destination,h,classification_confidence,classification_reason)
            result=await move.ainvoke(dict(source=file,destination=destination,classification_confidence=classification_confidence,classification_reason=classification_reason))
            if result.get('ok'):
                if journal is not None: journal.unlink(missing_ok=True)
                reconcile_identity(store,tid,scope)
                entry=next(e for i,e in scope.entries() if e and e['current_path']==dest.as_posix())
                return {'ok':True,'path':entry['current_path'],'document_id':entry['document_id']}
            return result
        async def index_hierarchy(document_id:str,description:str,summary:str):
            """Index a scoped catalog document with agent-written description and summary."""
            matches=[(i,e) for i,e in scope.entries() if e and e['document_id']==document_id]
            if len(matches)!=1: raise ValueError('Outside scope')
            i,e=matches[0]; source(workspace,e)
            if i != active["item"]: raise ValueError("Not current document")
            paths={'workspace/'+i['path'],'workspace/'+e['current_path']}
            progress=store.load_task(tid).progress
            if not any(r.path in paths and r.content_hash==e['content_hash'] for r in progress.processed_ranges) and not any('empty-inspected:'+p+':'+e['content_hash'] in progress.decisions for p in paths): raise ValueError('Inspect source first')
            result=await index.ainvoke(dict(document_id=document_id,description=description,summary=summary))
            if result.get('ok'):
                state=store.load_task(tid)
                if document_id not in state.progress.completed_items:
                    state.progress.completed_items.append(document_id); store.save_task(state,event_type='hierarchy_indexed')
            return result
        prompt=(root/'prompts'/'lab03_ingestion.txt').read_text(encoding='utf-8')
        async with AsyncSqliteSaver.from_conn_string(str(folder/'graph.sqlite3')) as cp:
            for item in scope.items:
                active['item']=item
                remaining=await pending()
                if not remaining['remaining']: continue
                for stage in ('organize','index'):
                    row=(await pending())['items'][0]
                    if stage=='organize' and row['document_id']: continue
                    if stage=='index' and not row['document_id']: raise ValueError('Organization incomplete')
                    action=organize if stage=='organize' else index_hierarchy
                    custom=[StructuredTool.from_function(coroutine=inspect_document), StructuredTool.from_function(coroutine=action,return_direct=True)]
                    import uuid
                    config={'configurable':{'thread_id':s.spec.thread_id+':'+stage+':'+uuid.uuid4().hex},'recursion_limit':24}
                    instruction=('Inspect the source then call organize with a full destination filename under data/topic/. ' if stage=='organize' else 'Inspect the source then call index_hierarchy with the exact catalog document_id and a factual description and summary. ')
                    agent,hook=await build(store,tid,cp,custom_tools=custom,custom_prompt=prompt+'\n'+instruction,custom_artifacts=False)
                    print('DOCUMENT:',row,'STAGE:',stage,flush=True)
                    await agent.ainvoke({'messages':[HumanMessage(content=instruction+json.dumps(row))]},config)
                    print('HOOKS:',hook.events,flush=True)
                    if stage=='organize' and not (await pending())['items'][0]['document_id']:
                        raise ValueError('Organization incomplete: '+row['path'])
                    if stage=='index' and (await pending())['remaining']:
                        raise ValueError('Indexing incomplete: '+row['path'])
            active['item']=None
            remaining=await pending()
            if store.load_task(tid).status==TaskStatus.RUNNING:
                store.transition(tid,TaskStatus.COMPLETED if not remaining['remaining'] else TaskStatus.PAUSED,reason='All scoped IDs verified by indexing tool' if not remaining['remaining'] else 'Remaining documents: '+str(remaining['remaining']))
    except BaseException as exc:
        if store.load_task(tid).status==TaskStatus.RUNNING: store.transition(tid,TaskStatus.PAUSED,reason=str(exc) or type(exc).__name__)
        if not isinstance(exc,BudgetExceededError): raise
    finally:
        state=store.load_task(tid); print('STATUS:',state.status.value,'REASON:',state.stop_reason,flush=True); print('USAGE:',state.usage.model_dump_json(),flush=True)

def main():
    for stream in (sys.stdout,sys.stderr):
        if hasattr(stream,'reconfigure'): stream.reconfigure(encoding='utf-8',errors='backslashreplace')
    p=argparse.ArgumentParser(); sub=p.add_subparsers(dest='command',required=True)
    a=sub.add_parser('start'); a.add_argument('--folder',required=True); a.add_argument('--include-existing',action='store_true'); a.add_argument('--tokens',type=int,default=600000)
    for name in ('resume','status'):
        a=sub.add_parser(name); a.add_argument('task_id'); a.add_argument('--worker-stopped',action='store_true')
        if name=='resume':
            for flag in ('tokens','steps','tools','runtime'): a.add_argument('--'+flag,type=int)
    asyncio.run(run(p.parse_args()))
if __name__=='__main__': main()
