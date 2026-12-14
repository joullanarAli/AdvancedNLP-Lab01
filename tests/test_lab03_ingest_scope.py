import hashlib
from hierarchical_retrieval.ingest import Scope, scope_files
import pytest

def test_scope_and_moved_document(tmp_path):
    p=tmp_path/'input'/'initial'; p.mkdir(parents=True)
    q=tmp_path/'input'/'new'; q.mkdir(); (q/'other.md').write_text('other')
    f=p/'a.md'; f.write_text('hello')
    items=scope_files(tmp_path,'input/initial',False,[])
    assert len(items)==1
    catalog=[]; scope=Scope(tmp_path,items,lambda:catalog)
    assert scope.allowed('input/initial/a.md')==f
    with pytest.raises(ValueError): scope.allowed('input/new/other.md')
    with pytest.raises(ValueError): scope.allowed('../outside')
    dest=tmp_path/'data'/'storage'/'a.md'; dest.parent.mkdir(parents=True); f.rename(dest)
    catalog.append(dict(document_id='id',original_path='input/initial/a.md',current_path='data/storage/a.md',content_hash=hashlib.sha256(b'hello').hexdigest()))
    assert scope.entries()[0][1]['document_id']=='id'
    assert scope.allowed('data/storage/a.md')==dest
    assert scope_files(tmp_path,'input/initial',False,catalog)[0]['id']=='id'
