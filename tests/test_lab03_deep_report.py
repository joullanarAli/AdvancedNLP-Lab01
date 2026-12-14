from hierarchical_retrieval.deep_report import render_deep_report

def test_exact_totals_and_partial_status():
    rows=[dict(tool='search_fulltext',args=dict(query='X',level='L2'),result=dict(ok=True,total=15,items=[dict(fragment_id='doc:1-2')],next_offset=1)),dict(tool='search_vector',args=dict(query='Y',level='L2'),result=dict(ok=True,ranked=True,items=[dict(fragment_id='doc:1-2',score=.7)]))]
    text=render_deep_report('child',rows+rows,'partial')
    assert text.count('total=15')==1
    assert 'ranked top-1 returned (total unknown)' in text
    assert 'completeness of the assignment is not asserted' in text
