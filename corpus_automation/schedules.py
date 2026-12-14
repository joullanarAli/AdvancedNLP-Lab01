"""Manage a real Temporal Schedule, not a local timer."""
import argparse
import asyncio
from datetime import timedelta
from dotenv import load_dotenv
from temporalio.client import (Client, Schedule, ScheduleActionStartWorkflow, ScheduleSpec, ScheduleIntervalSpec, SchedulePolicy, ScheduleOverlapPolicy)
from .config import Config

async def main():
    p=argparse.ArgumentParser(); p.add_argument('command',choices=['create','status','pause','resume','delete']); p.add_argument('--id',default='lab04-topics'); p.add_argument('--seconds',type=int,default=300); p.add_argument('--tokens',type=int,default=600000); a=p.parse_args()
    load_dotenv(); c=Config.from_env(); client=await Client.connect(c.address,namespace=c.namespace)
    handle=client.get_schedule_handle(a.id)
    if a.command=='create':
        if a.seconds<10 or a.tokens<1: p.error('Invalid interval or budget')
        await client.create_schedule(a.id,Schedule(action=ScheduleActionStartWorkflow('TopicWorkflow',{'tokens':a.tokens},id=a.id+'-run',task_queue=c.queue),spec=ScheduleSpec(intervals=[ScheduleIntervalSpec(every=timedelta(seconds=a.seconds))]),policy=SchedulePolicy(overlap=ScheduleOverlapPolicy.SKIP)))
    elif a.command=='status': print(await handle.describe())
    elif a.command=='pause': await handle.pause(note='Operator paused')
    elif a.command=='resume': await handle.unpause(note='Operator resumed')
    else: await handle.delete()

if __name__=='__main__': asyncio.run(main())
