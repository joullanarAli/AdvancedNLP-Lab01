import pytest
from corpus_automation.identity import ingestion_id


def test_identity_stable_and_distinct():
    h = 'a'*64
    assert ingestion_id('input/a.md',h) == ingestion_id('input/a.md',h)
    assert ingestion_id('input/a.md',h) != ingestion_id('input/b.md',h)
    assert ingestion_id('input/a.md',h) != ingestion_id('input/a.md','b'*64)

@pytest.mark.parametrize('path',['../a.md','input/../a.md','data/a.md','input/a.tmp','input\\a.md','/input/a.md'])
def test_reject_invalid_path(path):
    with pytest.raises(ValueError):
        ingestion_id(path,'a'*64)

def test_reject_invalid_hash():
    with pytest.raises(ValueError):
        ingestion_id('input/a.md','bad')
