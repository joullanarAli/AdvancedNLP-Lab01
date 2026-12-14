"""Rescan completed inputs; Temporal workflow IDs deduplicate repeated events."""
import asyncio
from pathlib import Path
from dotenv import load_dotenv
from temporalio.client import Client
from temporalio.exceptions import WorkflowAlreadyStartedError
from temporalio.common import WorkflowIDReusePolicy
from corpus_automation.config import Config
from corpus_automation.identity import ingestion_id
from hierarchical_retrieval.corpus import digest

async def main():
    load_dotenv()
    c = Config.from_env()
    client = await Client.connect(c.address, namespace=c.namespace)
    root = (Path.cwd()/'workspace').resolve()
    previous = {}
    submitted = set()
    while True:
        current = {}
        for p in sorted((root/'input').rglob('*')):
            if not p.is_file() or p.is_symlink() or not p.resolve().is_relative_to(root/'input') or p.suffix.lower() not in ('.md','.txt'):
                continue
            try:
                st = p.stat(); sig = (st.st_size,st.st_mtime_ns)
                current[p] = sig
                if previous.get(p) != sig:
                    continue
                raw = p.read_bytes(); st = p.stat()
                if sig != (st.st_size,st.st_mtime_ns):
                    continue
                path = p.relative_to(root).as_posix(); h = digest(raw); key = ingestion_id(path,h)
                if key in submitted:
                    continue
                try:
                    await client.start_workflow('IngestionWorkflow',{'path':path,'hash':h},id=key,task_queue=c.queue,id_reuse_policy=WorkflowIDReusePolicy.REJECT_DUPLICATE)
                    print('DETECTED:',path,'WORKFLOW:',key,flush=True)
                except WorkflowAlreadyStartedError:
                    print('DUPLICATE:',key,flush=True)
                submitted.add(key)
            except OSError as exc:
                print('SCAN ERROR:',p,exc,flush=True)
        previous = current
        await asyncio.sleep(3)

if __name__ == '__main__':
    asyncio.run(main())
