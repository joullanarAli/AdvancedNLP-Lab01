from corpus_automation.report_io import save, load, snapshot, render, run_key
from corpus_automation.move_journal import intent, reconcile
from hierarchical_retrieval.corpus import digest


def test_snapshot_and_partial():
    e={'document_id':'a','current_path':'data/a.md'}
    docs=snapshot([e,{'document_id':'b','current_path':'data/_reports/r.md'}])
    e['current_path']='changed'
    assert docs[0]['current_path']=='data/a.md'
    assert 'Status: partial' in render(dict(id='r',period='now',docs=docs,results={}))


def test_move_recovery(tmp_path):
    w=tmp_path/'workspace'; dst=w/'data'/'topic'/'a.md'; dst.parent.mkdir(parents=True); dst.write_bytes(b'hello'); h=digest(b'hello')
    save(w/'catalog.json',[])
    intent(tmp_path,'input/a.md','data/topic/a.md',h,'high','topic')
    reconcile(tmp_path,'input/a.md',h); reconcile(tmp_path,'input/a.md',h)
    rows=load(w/'catalog.json'); assert len(rows)==1 and rows[0]['content_hash']==h


def test_run_key():
    assert run_key('a')==run_key('a') and run_key('a')!=run_key('b')
