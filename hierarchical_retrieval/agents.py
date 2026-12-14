"""Read-only conversational agents using the existing durable harness."""
import json
import os
import sys
from pathlib import Path
from langchain_core.tools import StructuredTool
from langchain_mcp_adapters.client import MultiServerMCPClient
from harness.integrated import build
from harness.task import EvidenceRecord, TaskKind
from hierarchical_retrieval.corpus import source, layout
from .observations import observation_key

NAMES = {'corpus_list','document_structure','list_fragments','read_fragment','read_source_range','read_source_page','search_fulltext','search_grep','search_vector'}

def normalize(raw):
    # MCP adapters may return JSON strings or text content blocks.
    for _ in range(4):
        if isinstance(raw, str):
            raw = json.loads(raw)
        elif isinstance(raw, list) and len(raw)==1 and isinstance(raw[0],dict) and 'text' in raw[0]:
            raw = raw[0]['text']
        else:
            break
    if not isinstance(raw, dict):
        raise ValueError('Unexpected MCP response shape')
    return raw


def compact_search(raw):
    # Preserve pagination and source identifiers; full records remain accessible by ID.
    keys = ('document_id','fragment_id','path','title','start_line','end_line','page','line','field','score','text','summary')
    return {**raw, 'items': [{k:(v[:240] if k in ('text','summary') and isinstance(v,str) else v) for k,v in row.items() if k in keys} for row in raw.get('items',[])]} if raw.get('ok') else raw


def adapt(tool, observations=None, *, compact=True):
    async def invoke(**args):
        if tool.name in ('corpus_list','search_fulltext','search_grep','search_vector','list_fragments','document_structure'):
            args['size'] = min(args.get('size',2),2)
        cached = next((r['result'] for r in observations.rows() if observation_key(r['tool'],r['args']) == observation_key(tool.name,args)),None) if observations is not None else None
        raw = cached if cached is not None else normalize(await tool.ainvoke(args))
        if observations is not None and cached is None and raw.get('ok'):
            observations.add(tool.name,args,raw)
        if tool.name == 'corpus_list' and raw.get('ok'):
            return {**raw,'items':[{k:v for k,v in x.items() if k in ('document_id','path','title','folder','l1_id')} for x in raw['items']]}
        return compact_search(raw) if compact and tool.name.startswith('search_') else raw
    return StructuredTool.from_function(coroutine=invoke,name=tool.name,description=tool.description,args_schema=tool.args_schema)

async def retrieval_tools(store, tid, observations=None, *, compact=True):
    root = store.load_task(tid).spec.root / 'workspace'
    client = MultiServerMCPClient({'es': {'command':sys.executable,'args':[str(root/'mcp_es_server.py')], 'transport':'stdio','env':dict(os.environ, WORKSPACE=str(root), LAB03_ENABLE_SEARCH='1', LAB03_ENABLE_INDEXING='0', ELASTIC_INDEX='lab03_legacy_excerpts')}})
    remote = {t.name:t for t in await client.get_tools()}
    if not NAMES <= remote.keys(): raise RuntimeError(f'Missing MCP tools: {NAMES-remote.keys()}')
    async def read_fragment(fragment_id: str):
        """Read a source fragment by exact ID and persist verified L2 evidence."""
        entries=json.loads((root/'catalog.json').read_text(encoding='utf-8-sig'))
        doc_id=fragment_id.split(':',1)[0]
        entry=next((e for e in entries if e['document_id']==doc_id),None)
        if entry is None or fragment_id not in {f['fragment_id'] for f in layout(root,entry)[1]}:
            raise ValueError('Unknown source fragment ID')
        raw = await remote['read_fragment'].ainvoke({'fragment_id':fragment_id})
        raw = normalize(raw)
        if not raw.get('ok'): return raw
        f=raw['fragment']; entries=json.loads((root/'catalog.json').read_text(encoding='utf-8-sig'))
        e=next(e for e in entries if e['document_id']==f['document_id'])
        lines=source(root,e)
        if f['path']!=e['current_path'] or f['content_hash']!=e['content_hash'] or f['fragment_id']!=fragment_id or f['text']!='\n'.join(lines[f['start_line']-1:f['end_line']]): raise ValueError('Fragment provenance mismatch')
        s=store.load_task(tid)
        if f['text'].strip() and not any(x.claim==fragment_id for x in s.progress.evidence):
            s.progress.evidence.append(EvidenceRecord(claim=fragment_id,quote=f['text'],source_kind=TaskKind.LOCAL,source_ref='workspace/'+f['path'],document_id=f['document_id'],content_hash=f['content_hash'],start_line=f['start_line'],end_line=f['end_line'],start_page=f['page'],end_page=f['page']))
            store.save_task(s,event_type='lab03_verified_fragment')
        if observations is not None: observations.add('read_fragment',{'fragment_id':fragment_id},raw)
        return raw
    return [adapt(remote[n],observations,compact=compact) for n in sorted(NAMES-{'read_fragment'})]+[StructuredTool.from_function(coroutine=read_fragment)]

async def make_agent(store, tid, cp, tools, role, *, progress_key=None, custom_artifacts=True):
    prompt=(store.load_task(tid).spec.root/'prompts'/f'lab03_{role}.txt').read_text(encoding='utf-8')
    return await build(store,tid,cp,custom_tools=tools,custom_prompt=prompt, progress_key=progress_key, custom_artifacts=custom_artifacts)
