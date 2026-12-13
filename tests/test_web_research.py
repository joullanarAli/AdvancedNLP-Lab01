import asyncio
import httpx
import pytest
from harness.web_research import WebResearch,canonical_url
from harness.task import TaskSpec,TaskKind,TaskState,TaskStatus,TaskLimits,QueueStatus
from harness.state_store import StateStore,BudgetExceededError
from harness.budget import BudgetManager

async def fixture(query):
    return [{'url':f'https://example.org/{i}','title':f'Fixture {i}'} for i in range(55)]+[{'url':'https://example.org/0#duplicate'}]

def make(tmp_path,monkeypatch,handler,**limits):
    monkeypatch.chdir(tmp_path)
    store=StateStore(tmp_path/'tasks.db'); spec=TaskSpec.create(kind=TaskKind.WEB,goal='research',desired_result='overview',limits=TaskLimits(**limits)); store.create_task(TaskState(spec=spec)); store.transition(spec.task_id,TaskStatus.RUNNING)
    return WebResearch(BudgetManager(store,spec.task_id),fixture,transport=httpx.MockTransport(handler))

def test_discovery_cache(tmp_path,monkeypatch):
    calls=[]
    def handler(req):
        calls.append(str(req.url)); return httpx.Response(200,text='full source')
    w=make(tmp_path,monkeypatch,handler)
    async def run():
        assert len(await w.search('topic'))==55
        assert len(await w.search('topic'))==55
        w.select('https://example.org/0','relevant'); a=await w.fetch('https://example.org/0')
        restored=WebResearch(w.budget,fixture,transport=httpx.MockTransport(handler)); assert await restored.fetch('https://example.org/0')==a
        assert restored.artifacts.read(a['artifact_id'])['text']=='full source'
    asyncio.run(run()); assert len(calls)==1; assert w.state().usage.search_requests==1; assert w.state().usage.http_requests==1

@pytest.mark.parametrize('mode',['redirect','unavailable','large','budget'])
def test_fetch(tmp_path,monkeypatch,mode):
    def handler(req):
        if mode in ('redirect','budget') and req.url.path=='/0': return httpx.Response(302,headers={'location':'/1'})
        if mode=='unavailable': return httpx.Response(404)
        return httpx.Response(200,text='x'*200 if mode=='large' else 'ok')
    w=make(tmp_path,monkeypatch,handler,max_download_bytes=100,max_http_requests=1 if mode=='budget' else 5)
    async def run():
        await w.search('topic'); w.select('https://example.org/0','relevant')
        if mode=='redirect': await w.fetch('https://example.org/0'); assert w.state().usage.redirects==1
        else:
            with pytest.raises((ValueError,httpx.HTTPStatusError,BudgetExceededError)): await w.fetch('https://example.org/0')
    asyncio.run(run()); s=w.state(); assert len(s.progress.url_queue)==55
    if mode=='budget': assert s.status==TaskStatus.PAUSED and s.usage.http_requests==1 and s.progress.url_queue[0].status==QueueStatus.PENDING

def test_zero_search(tmp_path,monkeypatch):
    w=make(tmp_path,monkeypatch,lambda r: httpx.Response(200),max_search_requests=0)
    with pytest.raises(BudgetExceededError): asyncio.run(w.search('topic'))
    assert w.state().usage.search_requests==0

def test_readable_evidence(tmp_path,monkeypatch):
    html='<html><head><script>noise</script></head><body><p>State <b>persists</b> across restarts.</p></body></html>'
    w=make(tmp_path,monkeypatch,lambda r:httpx.Response(200,text=html))
    async def run():
        await w.search('topic'); url='https://example.org/0'; w.select(url,'relevant')
        a=await w.fetch(url)
        assert w.artifacts.read(a['artifact_id'])['text']=='State persists across restarts.'
        e=w.save_quote(url,'State is durable','State persists across restarts.')
        assert w.save_quote(url,'State is durable','State persists across restarts.')==e
        with pytest.raises(ValueError): w.save_quote(url,'bad','noise')
        assert len(w.state().progress.evidence)==1
        assert w.state().usage.downloaded_bytes==len(html.encode())
        assert len(w.state().progress.artifact_ids)==2
        await w.fetch(url)
        assert w.state().usage.cache_hits==1
    asyncio.run(run())
