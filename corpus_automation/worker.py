import asyncio

from dotenv import load_dotenv
from temporalio.client import Client
from temporalio.worker import Worker

from corpus_automation.config import Config
from corpus_automation.activities import (
    ingest_file,
    analyze_topics,
    publish_topics,
)
from corpus_automation.workflows import (
    IngestionWorkflow,
    TopicWorkflow,
)


async def main():
    load_dotenv()
    c = Config.from_env()

    client = await Client.connect(
        c.address,
        namespace=c.namespace,
    )

    worker = Worker(
        client,
        task_queue=c.queue,
        workflows=[
            IngestionWorkflow,
            TopicWorkflow,
        ],
        activities=[
            ingest_file,
            analyze_topics,
            publish_topics,
        ],
        max_concurrent_activities=1,
    )

    print(
        "WORKER READY:",
        c.address,
        c.namespace,
        c.queue,
        flush=True,
    )

    await worker.run()


if __name__ == "__main__":
    asyncio.run(main())