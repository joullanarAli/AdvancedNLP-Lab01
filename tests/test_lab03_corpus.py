import hashlib
from pathlib import Path
import pytest
from hierarchical_retrieval.corpus import layout, source, document_record, manifest
from hierarchical_retrieval.schema import mapping

def test_existing_catalog():
    root=Path(__file__).resolve().parents[1]/'workspace'
    assert len(manifest(root))>=18

def test_layout(tmp_path):
    (tmp_path/'data').mkdir(); p=tmp_path/'data/a.md'
    p.write_bytes(b'# A\nfirst\n\n=== PAGE 2 ===\nsecond\n# B\nlast\n')
    e=dict(document_id='d',current_path='data/a.md',title='A',content_hash=hashlib.sha256(p.read_bytes()).hexdigest())
    record,parts=document_record(tmp_path,e,'description','summary')
    assert [line for f in parts for line in f['text'].split('\n')]==source(tmp_path,e)
    assert [f['fragment_id'] for f in parts]==[f['fragment_id'] for f in layout(tmp_path,e)[1]]
    assert [f['page'] for f in parts]==[None,2,2]
    assert len(record['sections'])==3
    p.write_text('changed')
    with pytest.raises(ValueError): source(tmp_path,e)
    with pytest.raises(ValueError): source(tmp_path,{**e,'current_path':'../a.md'})

def test_schema():
    for level in ('L1','L2'):
        assert mapping(level)['properties']['embedding']['dims']==384
