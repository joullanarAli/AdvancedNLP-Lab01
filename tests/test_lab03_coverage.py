from hierarchical_retrieval.exhaustive import Coverage, literal_phrase

def test_coverage_reopen(tmp_path):
    (tmp_path/'artifacts').mkdir()
    scan=dict(id='a',assignment='find literal phrase "abc"',folder='data/recovery',queue=[1,2],visited=[1])
    Coverage(tmp_path).save('parent',scan)
    reopened=Coverage(tmp_path)
    assert reopened.load('parent','a')==scan
    assert reopened.pending('parent',scan['assignment'],scan['folder'])==[scan]
    assert reopened.pending('other',scan['assignment'],scan['folder'])==[]
    scan['visited'].append(2)
    reopened.save('parent',scan)
    assert reopened.pending('parent',scan['assignment'],scan['folder'])==[]

def test_literal_phrase():
    assert literal_phrase('find literal phrase "abc"')=='abc'
    assert literal_phrase('find exact phrase “abc”')=='abc'
    assert literal_phrase('compare concepts') is None
