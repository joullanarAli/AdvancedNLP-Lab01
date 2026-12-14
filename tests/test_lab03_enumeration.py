import pytest
from hierarchical_retrieval.coverage_tools import result_page, check_page

def test_all_pages():
    rows=list(range(7)); offset=0; seen=[]
    while offset is not None:
        p=result_page(rows,offset)
        check_page(dict(ok=True,**p),offset)
        seen.extend(p['items']); offset=p['next_offset']
    assert seen==rows

def test_ranked_rejected():
    with pytest.raises(ValueError):
        check_page(dict(ok=True,ranked=True,total=1,items=[1],next_offset=None),0)

def test_stalled_cursor_rejected():
    with pytest.raises(ValueError):
        check_page(dict(ok=True,total=3,items=[],next_offset=0),0)
