"""Read-only live MCP functional verification. Run from repository root."""
import asyncio
import json
import os
import sys
from pathlib import Path
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

async def main():
    root = Path.cwd()
    manifest = json.loads((root/'test_data/lab03_manifest.json').read_text(encoding='utf-8'))
    env = dict(os.environ, WORKSPACE=str(root/'workspace'), LAB03_ENABLE_SEARCH='1', LAB03_ENABLE_INDEXING='0', ELASTIC_INDEX='lab03_legacy_excerpts')
    params = StdioServerParameters(command=sys.executable,args=[str(root/'workspace/mcp_es_server.py')],env=env)
    async with stdio_client(params) as (r,w):
        async with ClientSession(r,w) as session:
            await session.initialize()
            names={t.name for t in (await session.list_tools()).tools}
            required={'corpus_list','document_structure','list_fragments','read_fragment','read_source_range','read_source_page','search_fulltext','search_grep','search_vector'}
            assert required <= names, required-names
            print('PASS MCP tool discovery',flush=True)
            async def call(name, **args):
                result=await session.call_tool(name,args)
                assert not result.isError, result
                value=json.loads(result.content[0].text)
                assert value.get('ok'), (name,value)
                return value
            async def pages(name, **args):
                offset=0; rows=[]
                while True:
                    p=await call(name,offset=offset,size=3,**args)
                    rows.extend(p['items'])
                    if p['next_offset'] is None:
                        assert len(rows)==p['total'], (name,len(rows),p['total'])
                        return rows
                    assert p['next_offset']>offset
                    offset=p['next_offset']
            docs=await pages('corpus_list')
            assert len(docs)==len(manifest)==50
            assert {d['document_id'] for d in docs}=={d['document_id'] for d in manifest}
            print('PASS L0 complete pagination: 50 documents',flush=True)
            target=next(d for d in docs if d['path'].endswith('/new_recovery_01.md'))
            did=target['document_id']; folder=target['path'].rsplit('/',1)[0]
            scoped=await pages('corpus_list',folder=folder)
            assert len(scoped)==5 and all(d['path'].startswith(folder+'/') for d in scoped)
            structure=await call('document_structure',document_id=did,size=1)
            assert structure['document']['document_id']==did and structure['sections']['total']>=1
            fragments=await pages('list_fragments',document_id=did)
            assert len(fragments)==3 and len({f['fragment_id'] for f in fragments})==3
            lines=(root/'workspace'/target['path']).read_text(encoding='utf-8-sig').splitlines()
            for i,f in enumerate(fragments):
                item=await call('read_fragment',fragment_id=f['fragment_id'])
                assert item['l1_id']==did and item['fragment']==f
                assert item['previous']==(fragments[i-1]['fragment_id'] if i else None)
                assert item['next']==(fragments[i+1]['fragment_id'] if i+1<len(fragments) else None)
                assert f['text']=='\n'.join(lines[f['start_line']-1:f['end_line']])
            source=await call('read_source_range',document_id=did,start_line=1,end_line=7)
            assert source['text']=='\n'.join(lines)
            print('PASS L1/L2 navigation, neighbors and verbatim source',flush=True)
            for level in ('L1','L2'):
                for method,query in [('fulltext','recovery'),('grep','NEW-RECOVERY-01'),('vector','save traversal progress before continuing')]:
                    name='search_'+method
                    rows=(await call(name,level=level,query=query,document_id=did,size=5))['items'] if method=='vector' else await pages(name,level=level,query=query,document_id=did)
                    assert rows and all(x['document_id']==did for x in rows), (level,method,rows)
                    if method=='grep': assert all(query in x['text'] for x in rows)
                    print(f'PASS {level} {method}: {len(rows)} scoped hits',flush=True)
            hits=await pages('search_grep',level='L2',query='NEW-RECOVERY-',folder=folder)
            assert len(hits)==5 and len({x['document_id'] for x in hits})==5
            assert all(x['line']==7 for x in hits)
            print('PASS complete grep pagination: five matches, including later page',flush=True)
            hits=await pages('search_fulltext',level='L2',query='cursor',folder=folder)
            assert {x['document_id'] for x in hits}=={x['document_id'] for x in scoped}
            print('PASS complete fulltext pagination',flush=True)
            print('ALL LIVE CHECKS PASSED',flush=True)

if __name__=='__main__':
    asyncio.run(main())
