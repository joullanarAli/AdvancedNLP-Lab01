from datetime import timedelta
from temporalio import workflow
from temporalio.common import RetryPolicy

@workflow.defn
class IngestionWorkflow:
    @workflow.run
    async def run(self, payload: dict) -> dict:
        return await workflow.execute_activity('ingest_file', payload,
            result_type=dict, start_to_close_timeout=timedelta(minutes=70),
            schedule_to_close_timeout=timedelta(hours=4), heartbeat_timeout=timedelta(seconds=45),
            retry_policy=RetryPolicy(initial_interval=timedelta(seconds=5), maximum_interval=timedelta(seconds=30), maximum_attempts=3))

@workflow.defn
class TopicWorkflow:
    @workflow.run
    async def run(self, payload: dict) -> dict:
        retry=RetryPolicy(initial_interval=timedelta(seconds=5),maximum_attempts=3)
        key=await workflow.execute_activity('analyze_topics',{'period':workflow.now().isoformat(),'tokens':payload.get('tokens',600000)},result_type=str,start_to_close_timeout=timedelta(minutes=70),schedule_to_close_timeout=timedelta(hours=4),heartbeat_timeout=timedelta(seconds=90),retry_policy=retry)
        return await workflow.execute_activity('publish_topics',key,result_type=dict,start_to_close_timeout=timedelta(minutes=10),schedule_to_close_timeout=timedelta(minutes=35),retry_policy=retry)
