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

@activity.defn
async def analyze_topics(payload: dict) -> str:
    from corpus_automation.topics import analyze
    info=activity.info()
    print('TOPICS WORKFLOW:',info.workflow_id,'RUN:',info.workflow_run_id,'ATTEMPT:',info.attempt,flush=True)
    async def beat():
        while True:
            activity.heartbeat('topic analysis'); await asyncio.sleep(5)
    task=asyncio.create_task(beat())
    try:
        async with writer_lock(Path.cwd()/'artifacts'/'lab04-writer.lock'):
            return await analyze(Path.cwd().resolve(),info.workflow_id+'-'+info.workflow_run_id,payload['period'],payload['tokens'])
    finally:
        task.cancel(); await asyncio.gather(task,return_exceptions=True)

@activity.defn
async def publish_topics(key: str) -> dict:
    from corpus_automation.topics import publish

    info = activity.info()

    print(
        "PUBLICATION WORKFLOW:", info.workflow_id,
        "RUN:", info.workflow_run_id,
        "ATTEMPT:", info.attempt,
        "REPORT_KEY:", key,
        flush=True,
    )

    async with writer_lock(
        Path.cwd() / "artifacts" / "lab04-writer.lock"
    ):
        result = publish(Path.cwd().resolve(), key)

    print(
        "PUBLICATION RESULT:", result,
        flush=True,
    )

    return result
