"""Conversational ReAct file organizer with application-owned catalog."""
import asyncio
import datetime as dt
import json
import os
import pathlib
import sys
import uuid
from collections import defaultdict
from dotenv import load_dotenv

ROOT = pathlib.Path(__file__).resolve().parent
load_dotenv(ROOT / '.env')
WORKSPACE = pathlib.Path(os.getenv('WORKSPACE', str(ROOT / 'workspace'))).resolve()
os.environ['WORKSPACE'] = str(WORKSPACE)
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage
from langchain_core.tools import StructuredTool
from langchain_openai import ChatOpenAI
from langgraph.prebuilt import create_react_agent
from langchain_mcp_adapters.client import MultiServerMCPClient
from tools import file_tools, skill_tools

RUN_ID = uuid.uuid4().hex
TRACE = None
TURN = 0


def log(event, **fields):
    record = dict(timestamp=dt.datetime.now(dt.timezone.utc).isoformat(),
                  run_id=RUN_ID, turn=TURN, event=event, **fields)
    line = json.dumps(record, ensure_ascii=False, default=str)
    if TRACE:
        TRACE.write(line + '\n')
        TRACE.flush()
    if event not in ('tool_result', 'graph_transition'):
        print(line)


def unpack(value):
    if isinstance(value, ToolMessage):
        return unpack(value.content)
    if isinstance(value, str):
        return unpack(json.loads(value))
    if isinstance(value, dict):
        if 'ok' in value:
            return value
        if 'text' in value:
            return unpack(value['text'])
        for key in ('structuredContent', 'content'):
            if key in value:
                return unpack(value[key])
    if isinstance(value, list):
        for item in value:
            try:
                return unpack(item)
            except (ValueError, TypeError):
                continue
    raise ValueError('Unrecognized tool response')


def read_catalog():
    path = WORKSPACE / 'catalog.json'
    data = json.loads(path.read_text(encoding='utf-8-sig')) if path.exists() else []
    if not isinstance(data, list) or any(not isinstance(x, dict) for x in data):
        raise ValueError('Invalid catalog')
    return data


def save_catalog(data):
    path = WORKSPACE / 'catalog.json'
    temp = path.with_suffix('.json.tmp')
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    temp.replace(path)


class ManagedTools:
    def __init__(self, mcp_tools):
        self.remote = {t.name: t for t in mcp_tools}
        self.lock = asyncio.Lock()

    async def remote_call(self, name, args):
        log('internal_tool_call', name=name, args=args)
        try:
            result = unpack(await self.remote[name].ainvoke(args))
        except Exception as exc:
            result = {'ok': False, 'error': str(exc)}
        log('tool_result', name=name, result=result, internal=True)
        return result

    async def sync(self, entry):
        result = await self.remote_call('update_path', {
            'document_id': entry['document_id'], 'new_path': entry['current_path']})
        expected = entry.get('indexing_status') in ('indexed', 'partial', 'partially_indexed')
        success = result.get('ok') and (result.get('updated', 0) > 0 or not expected)
        entry['elasticsearch_sync_status'] = ('synced' if result.get('updated', 0) else 'no_matching_excerpts') if success else 'pending'
        entry['elasticsearch_sync_error'] = '' if success else result.get('error', 'Expected indexed excerpts were not found')
        return result

    async def retry(self):
        async with self.lock:
            catalog = read_catalog()
            for entry in catalog:
                if entry.get('elasticsearch_sync_status') in ('pending', 'failed'):
                    await self.sync(entry)
                    save_catalog(catalog)

    async def moved(self, result):
        catalog = read_catalog()
        entry = next((x for x in catalog if x.get('document_id') == result['document_id']), None)
        existing = entry is not None
        dest = result['destination'].replace('\\', '/')
        if entry is None:
            entry = dict(document_id=result['document_id'], original_path=result['source'],
                         title=pathlib.Path(dest).stem.replace('_', ' ').title(),
                         indexing_status='not_indexed', note='')
            catalog.append(entry)
        entry.update(current_path=dest, category=dest.split('/')[1], content_hash=result['content_hash'])
        if result.get('classification_confidence') is not None or not existing:
            entry['classification_confidence'] = result.get('classification_confidence')
        if result.get('classification_reason') or not existing:
            entry['classification_reason'] = result.get('classification_reason', '')
        if existing:
            entry['elasticsearch_sync_status'] = 'pending'
        save_catalog(catalog)
        log('catalog_saved', document_id=entry['document_id'], path=dest)
        if existing:
            result['elasticsearch_sync'] = await self.sync(entry)
            save_catalog(catalog)
            result['elasticsearch_sync_status'] = entry['elasticsearch_sync_status']
        return result

    async def indexed(self, args, result):
        catalog = read_catalog()
        confirmed = set(result.get('canonical_excerpt_ids', []))
        totals = defaultdict(set)
        for ex in args.get('excerpts', []):
            if isinstance(ex, dict) and ex.get('document_id'):
                totals[ex['document_id']].add(f"{ex['document_id']}:{ex.get('start_line')}-{ex.get('end_line')}")
        for entry in catalog:
            doc = entry['document_id']
            if doc not in totals:
                continue
            count = await self.remote_call('count_excerpts', {'document_id': doc})
            successes = totals[doc] & confirmed
            if successes == totals[doc] and result.get('ok'):
                entry['indexing_status'] = 'indexed'
            elif successes or (count.get('ok') and count.get('count', 0)):
                entry['indexing_status'] = 'partial'
            elif count.get('ok'):
                entry['indexing_status'] = 'not_indexed'
            entry['last_indexing_error'] = '' if result.get('ok') else str(result.get('error') or result.get('rejected', []))
        save_catalog(catalog)

    def wrap(self, tool):
        async def execute(**args):
            async with self.lock:
                log('tool_call', name=tool.name, args=args)
                result = None
                try:
                    # Reject malformed catalog before side effects.
                    if tool.name in ('move', 'upsert_excerpts'):
                        read_catalog()
                    result = unpack(await tool.ainvoke(args))
                    if tool.name == 'move' and result.get('ok'):
                        result = await self.moved(result)
                    elif tool.name == 'upsert_excerpts':
                        await self.indexed(args, result)
                except Exception as exc:
                    result = {'ok': False, 'error': str(exc), 'previous_result': result}
                log('tool_result', name=tool.name, result=result)
                return result
        return StructuredTool.from_function(coroutine=execute, name=tool.name,
                    description=tool.description, args_schema=tool.args_schema,
                    handle_validation_error=lambda e: json.dumps({'ok': False, 'error': str(e)}))


async def build_agent():
    token = os.getenv('ITMO_LLM_TOKEN')
    if not token:
        raise RuntimeError('ITMO_LLM_TOKEN is missing')
    client = MultiServerMCPClient({'es': {'command': sys.executable,
        'args': [str(WORKSPACE / 'mcp_es_server.py')], 'transport': 'stdio',
        'env': {**os.environ, 'WORKSPACE': str(WORKSPACE)}}})
    remote = await client.get_tools()
    managed = ManagedTools(remote)
    all_tools = [managed.wrap(t) for t in file_tools + skill_tools + remote]
    llm = ChatOpenAI(model=os.getenv('ITMO_LLM_MODEL', 'qwen3.8-27b'),
        base_url=os.getenv('ITMO_LLM_BASE_URL', 'http://10.32.2.11:35000/v1'),
        api_key=token, temperature=0.1, max_tokens=4096, timeout=60, max_retries=1)
    prompt = (ROOT / 'prompts/system_prompt.txt').read_text(encoding='utf-8')
    agent = create_react_agent(llm, all_tools, prompt=prompt, version="v2")
    log('startup', model=llm.model_name, tools=sorted(t.name for t in all_tools))
    return agent, managed


def read_user():
    line = input('You: ')
    if line.strip() != '/multi':
        return line
    print('Enter multiline request; finish with /end on its own line.')
    lines = []
    while True:
        line = input('... ')
        if line.strip() == '/end':
            return '\n'.join(lines)
        lines.append(line)


async def main():
    global TRACE, TURN
    folder = ROOT / 'traces'
    folder.mkdir(exist_ok=True)
    path = folder / f'demo_session_{RUN_ID}.txt'
    with path.open('x', encoding='utf-8') as trace:
        TRACE = trace
        try:
            agent, managed = await build_agent()
            history = []
            print('Type exit to quit; /multi for multiline input.')
            while True:
                try:
                    user = read_user()
                except (EOFError, KeyboardInterrupt):
                    break
                if user.strip().lower() == 'exit':
                    break
                if not user.strip():
                    continue
                TURN += 1
                log('user', text=user)
                current = history + [HumanMessage(content=user)]
                try:
                    await managed.retry()
                    async for state in agent.astream({'messages': current},
                            config={'recursion_limit': 80}, stream_mode='values'):
                        messages = state['messages']
                        for message in messages[len(current):]:
                            log('graph_transition', message_type=message.type,
                                content=message.content, tool_calls=getattr(message, 'tool_calls', []))
                        current = list(messages)
                    last = current[-1]
                    if not isinstance(last, AIMessage) or last.tool_calls or not last.content:
                        raise RuntimeError('Agent did not produce a final response')
                    history = current
                    log('assistant', text=last.content)
                except Exception as exc:
                    log('turn_error', error=str(exc))
                    # Keep only completed tool-call groups, avoiding orphan calls.
                    safe = list(current)
                    while safe and isinstance(safe[-1], ToolMessage):
                        safe.pop()
                    if safe and isinstance(safe[-1], AIMessage) and safe[-1].tool_calls:
                        safe.pop()
                    history = safe
                    print('Turn failed. Completed filesystem/catalog changes are retained; inspect before retrying.')
        finally:
            log('session_end')
            TRACE = None


if __name__ == '__main__':
    asyncio.run(main())
