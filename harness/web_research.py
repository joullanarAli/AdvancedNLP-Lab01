"""Task-scoped research service. One active worker per task; no hidden redirects."""
import asyncio
import ipaddress
import json
import socket
import sys
import time
from urllib.parse import urlsplit, urlunsplit, urljoin
from uuid import uuid4
import httpx
from harness.task import QueueStatus, URLRecord, TaskStatus, EvidenceRecord, TaskKind
from harness.web_text import readable_text
from harness.guardrails import ExecutionGuardrails
from harness.artifacts import ArtifactStore
from harness.state_store import BudgetExceededError


def canonical_url(url):
    p = urlsplit(url)
    if p.scheme not in ('http', 'https') or not p.hostname or p.username or p.password:
        raise ValueError('Only public HTTP(S) URLs without credentials are allowed')
    port = p.port
    if port not in (None, 80, 443):
        raise ValueError('Nonstandard port')
    return urlunsplit((p.scheme, p.netloc.lower(), p.path or '/', p.query, ''))


async def public_url(url):
    url = canonical_url(url)
    p = urlsplit(url)
    addresses = await asyncio.get_running_loop().getaddrinfo(p.hostname, p.port or (443 if p.scheme == 'https' else 80), type=socket.SOCK_STREAM)
    if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
        raise ValueError('Nonpublic address')
    return url


class BraveSearch:
    """Optional real provider; API key supplied by environment, never persisted."""
    def __init__(self, api_key):
        if not api_key:
            raise ValueError('BRAVE_SEARCH_API_KEY required')
        self.api_key = api_key

    async def __call__(self, query):
        async with httpx.AsyncClient(follow_redirects=False, trust_env=False) as client:
            r = await client.get('https://api.search.brave.com/res/v1/web/search', params={'q': query, 'count': 20}, headers={'X-Subscription-Token': self.api_key})
            r.raise_for_status()
            return [{'url': x['url'], 'title': x.get('title',''), 'snippet': x.get('description','')} for x in r.json().get('web',{}).get('results',[])]


class TavilySearch:
    """One bounded search API request; snippets are discovery data only."""
    def __init__(self, api_key, *, transport=None):
        if not api_key:
            raise ValueError('TAVILY_API_KEY required')
        self.api_key = api_key
        self.transport = transport

    async def __call__(self, query):
        async with httpx.AsyncClient(transport=self.transport, timeout=20,
                                     follow_redirects=False, trust_env=False) as client:
            r = await client.post('https://api.tavily.com/search',
                headers={'Authorization': f'Bearer {self.api_key}'},
                json={'query': query, 'max_results': 5, 'search_depth': 'basic'})
            r.raise_for_status()
            return [{'url': x['url'], 'title': x.get('title', ''),
                     'snippet': x.get('content', '')}
                    for x in r.json().get('results', []) if x.get('url')]


class DDGSSearch:
    """Run the blocking search client in a cancellable child process."""
    async def __call__(self, query):
        code = (
            "import json,sys; from ddgs import DDGS; "
            "print(json.dumps(DDGS(timeout=10).text(sys.argv[1], max_results=5, backend='yahoo')))"
        )
        proc = await asyncio.create_subprocess_exec(
            sys.executable, '-c', code, query,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
        try:
            out, err = await asyncio.wait_for(proc.communicate(), timeout=25)
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
        if proc.returncode:
            raise RuntimeError(f'DDGS search subprocess failed (exit {proc.returncode}): {err.decode("utf-8", errors="replace")[-1200:]}')
        return [{'url': x['href'], 'title': x.get('title', ''),
                 'snippet': x.get('body', '')}
                for x in json.loads(out) if x.get('href')]


class WebResearch:
    def __init__(self, budget, provider, *, transport=None):
        self.budget = budget
        self.store = budget.store
        self.task_id = budget.task_id
        self.guard = ExecutionGuardrails(budget)
        self.provider = provider
        self.transport = transport  # trusted test injection only
        self.artifacts = ArtifactStore(self.state().spec.root, self.task_id)

    def state(self):
        return self.store.load_task(self.task_id)

    def save(self, state):
        return self.store.save_task(state)

    def record(self, state, url):
        record = next((r for r in state.progress.url_queue if r.url == url), None)
        if record is None:
            raise ValueError('URL not discovered; use the exact URL returned by web_search')
        return record

    async def search(self, query):
        self.guard._running()
        if not query.strip() or len(query)>500:
            raise ValueError('Invalid query')
        s = self.state()
        if query in s.progress.search_queries:
            s.usage.cache_hits += 1; self.save(s)
            return [r.model_dump(mode='json') for r in s.progress.url_queue if r.discovered_from == query]
        results = await self.guard.run_action('search', 'search:'+uuid4().hex, {'query':query}, lambda: self.provider(query), retry_safe=False)
        s = self.state()
        s.progress.search_queries.append(query)
        seen = {r.url for r in s.progress.url_queue}
        for item in results[:100]:
            try: url = canonical_url(item['url'])
            except (ValueError, KeyError): continue
            if url not in seen:
                s.progress.url_queue.append(URLRecord(url=url,title=str(item.get('title',''))[:300],snippet=str(item.get('snippet',''))[:1000],discovered_from=query))
                seen.add(url)
        self.save(s)
        return [r.model_dump(mode='json') for r in s.progress.url_queue if r.discovered_from == query]

    def select(self, url, reason, *, reject=False):
        self.guard._running()
        if not reason.strip(): raise ValueError('Reason required')
        s=self.state(); r=self.record(s,canonical_url(url))
        if r.status not in (QueueStatus.PENDING, QueueStatus.ERROR, QueueStatus.SKIPPED): raise ValueError('Already active or read')
        r.status=QueueStatus.SKIPPED if reject else QueueStatus.PENDING
        r.selection_reason='' if reject else reason
        r.rejection_reason=reason if reject else ''
        self.save(s)

    async def fetch(self, url):
        self.guard._running()
        url=canonical_url(url); s=self.state(); r=self.record(s,url)
        if r.status==QueueStatus.DONE:
            s.usage.cache_hits += 1; self.save(s)
            return self.artifacts.metadata(r.artifact_id)
        if r.status!=QueueStatus.PENDING or not r.selection_reason: raise ValueError('Select pending URL first')
        r.status=QueueStatus.RUNNING; r.attempts+=1; self.save(s)
        group='fetch:'+uuid4().hex; current=url; redirect=False; retry=False; visited={url}; n=0
        try:
            async with httpx.AsyncClient(transport=self.transport,follow_redirects=False,trust_env=False) as client:
                while True:
                    s=self.guard._running(); limits=s.spec.limits
                    if self.transport is None: await asyncio.wait_for(public_url(current),limits.http_timeout_seconds)
                    key=f'{group}:{n}'; n+=1
                    auth=self.store.begin_action(self.task_id,key,'http',{'url':current,'logical_key':group,'redirect':redirect,'retry':retry})
                    if not auth['created']: raise RuntimeError('Duplicate request')
                    start=time.monotonic(); error=None
                    async def request():
                        async with client.stream('GET',current) as response:
                            if response.status_code in (301,302,303,307,308): return ('redirect',response.headers['location'])
                            response.raise_for_status()
                            raw=bytearray()
                            async for chunk in response.aiter_bytes(chunk_size=8192):
                                if len(raw)+len(chunk)>limits.max_download_bytes: raise ValueError('Download limit exceeded')
                                raw.extend(chunk)
                            return ('body',(raw.decode(response.encoding or 'utf-8',errors='replace'),len(raw)))
                    try: kind,value=await asyncio.wait_for(request(),min(limits.http_timeout_seconds,limits.max_runtime_seconds-s.usage.elapsed_seconds))
                    except BaseException as exc: error=exc
                    finally:
                        self.store.finish_action(self.task_id,key,error=type(error).__name__ if error else None)
                        self.store.record_elapsed(self.task_id,time.monotonic()-start)
                    if error:
                        if isinstance(error,(TimeoutError,httpx.TransportError)) and sum(bool(o['request'].get('retry')) for o in self.store.list_operations(self.task_id) if o['request'].get('logical_key')==group)<limits.max_retries:
                            retry=True; redirect=False
                            start=time.monotonic()
                            try: await asyncio.sleep(min(limits.retry_backoff_seconds*2**min(n-1,20),max(0,limits.max_runtime_seconds-self.state().usage.elapsed_seconds)))
                            finally: self.store.record_elapsed(self.task_id,time.monotonic()-start)
                            continue
                        raise error
                    if kind=='redirect':
                        current=canonical_url(urljoin(current,value))
                        if current in visited: raise ValueError('Redirect loop')
                        visited.add(current); redirect=True; retry=False; continue
                    raw, byte_count = value
                    raw_id=self.artifacts.put('web-raw:'+url,url,raw)
                    text=readable_text(raw)
                    if not text.strip(): raise ValueError('No readable source text')
                    aid=self.artifacts.put('web:'+url,url,text)
                    meta=self.artifacts.metadata(aid)
                    s=self.state(); r=self.record(s,url); r.status=QueueStatus.DONE; r.final_url=current; r.artifact_id=aid; r.content_hash=meta['digest']; r.error=None
                    s.usage.downloaded_bytes += byte_count
                    for artifact_id in (raw_id,aid):
                        if artifact_id not in s.progress.artifact_ids: s.progress.artifact_ids.append(artifact_id)
                    self.save(s); return meta
        except BaseException as exc:
            s=self.state(); r=self.record(s,url); r.status=QueueStatus.PENDING if isinstance(exc,(BudgetExceededError,asyncio.CancelledError)) else QueueStatus.ERROR; r.error=type(exc).__name__; self.save(s)
            if isinstance(exc,asyncio.CancelledError) and self.state().status==TaskStatus.RUNNING: self.store.transition(self.task_id,TaskStatus.PAUSED,reason='Fetch cancelled')
            raise

    def save_quote(self, url, claim, quote):
        self.guard._running()
        s=self.state(); r=self.record(s,canonical_url(url))
        if r.status != QueueStatus.DONE or not quote.strip() or not claim.strip() or not self.artifacts.search(r.artifact_id,quote,1):
            raise ValueError('Quote not verified against fetched text')
        for e in s.progress.evidence:
            if e.source_ref == r.url and e.quote == quote and e.claim == claim:
                return e
        ev=EvidenceRecord(claim=claim,quote=quote,source_kind=TaskKind.WEB,source_ref=r.url,artifact_id=r.artifact_id,content_hash=r.content_hash)
        s.progress.evidence.append(ev); self.save(s); return ev
