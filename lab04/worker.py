import asyncio
from dotenv import load_dotenv
from temporalio.client import Client
from temporalio.worker import Worker
from lab04.config import Config
from lab04.activities import ingest_file
from lab04.workflows import IngestionWorkflow

async def main():
    load_dotenv()
    c = Config.from_env()
    client = await Client.connect(c.address, namespace=c.namespace)
    print('WORKER READY:', c.address, c.namespace, c.queue, flush=True)
    await Worker(client,task_queue=c.queue,workflows=[IngestionWorkflow],activities=[ingest_file],max_concurrent_activities=1).run()

if __name__ == '__main__':
    asyncio.run(main())
