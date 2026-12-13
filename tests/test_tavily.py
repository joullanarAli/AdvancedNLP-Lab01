import asyncio
import json
import httpx
import pytest
from harness.web_research import TavilySearch


def test_tavily_mapping():
    def handler(req):
        assert req.method == 'POST'
        assert str(req.url) == 'https://api.tavily.com/search'
        assert req.headers['Authorization'] == 'Bearer test-key'
        assert json.loads(req.content) == {'query':'topic','max_results':5,'search_depth':'basic'}
        return httpx.Response(200,json={'results':[{'url':'https://example.org','title':'Title','content':'Snippet'}]})
    assert asyncio.run(TavilySearch('test-key',transport=httpx.MockTransport(handler))('topic')) == [{'url':'https://example.org','title':'Title','snippet':'Snippet'}]


@pytest.mark.parametrize('status',[401,429,503])
def test_tavily_failure(status):
    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(TavilySearch('test-key',transport=httpx.MockTransport(lambda req: httpx.Response(status)))('topic'))
