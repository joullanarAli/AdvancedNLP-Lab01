import asyncio
from pathlib import Path
from temporalio import activity
from temporalio.exceptions import ApplicationError
from corpus_automation.ingestion import execute
from corpus_automation.lock import writer_lock

@activity.defn
async def ingest_file(payload: dict) -> dict:
    info = activity.info()
    print('WORKFLOW:', info.workflow_id, 'RUN:', info.workflow_run_id, 'ATTEMPT:', info.attempt, flush=True)
    async def heartbeat():
        while True:
            activity.heartbeat('ingestion active or waiting for writer lock')
            await asyncio.sleep(5)
    beat = asyncio.create_task(heartbeat())
    try:
        async with writer_lock(Path.cwd()/'artifacts'/'lab04-writer.lock'):
            result = await execute(payload['path'],payload['hash'],payload.get('tokens',100000))
        if result['status'] != 'completed':
            raise ApplicationError('Ingestion incomplete: '+str(result), non_retryable=True)
        return result
    finally:
        beat.cancel()
        await asyncio.gather(beat, return_exceptions=True)
