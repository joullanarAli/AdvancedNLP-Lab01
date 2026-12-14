from hierarchical_retrieval.coverage_tools import literal_phrase, requested_searches, enumeration_progress


def test_exact_query():
    a='Enumerate all pages of non-ranked grep and full-text results for the exact query "Persist a cursor before resuming traversal."'
    phrase=literal_phrase(a)
    assert phrase=='Persist a cursor before resuming traversal.'
    assert phrase not in 'NEW-RECOVERY-03'
    assert len(requested_searches(a))==2


def test_resume_pages():
    r=dict(method='grep',level='L2',query='x')
    pages=[dict(**r,offset=i,result=dict(ok=True,total=5,items=list(range(i,min(i+2,5))),next_offset=i+2 if i+2<5 else None)) for i in (0,2,4)]
    assert enumeration_progress(pages[:2],r)['next_offset']==4
    assert enumeration_progress(pages,r)['completed']
    assert enumeration_progress(pages,r)['returned']==5


def test_semantic_not_literal():
    assert literal_phrase('Find passages about recovery') is None
    assert requested_searches('Find passages about recovery')==[]
