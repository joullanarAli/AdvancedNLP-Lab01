import sqlite3
import subprocess
import sys
import pytest
from harness.artifacts import ArtifactStore


def test_restart(tmp_path):
    a=ArtifactStore(tmp_path,'task')
    aid=a.put('op','cat','x'*20000+'CONTROL-742')
    code='from harness.artifacts import ArtifactStore; import sys; a=ArtifactStore(sys.argv[1],"task"); assert a.read(sys.argv[2],20000,11)["text"]=="CONTROL-742"'
    subprocess.run([sys.executable,'-c',code,str(tmp_path),aid],check=True)
    assert a.search(aid,'CONTROL-742')==[{'start':20000,'end':20011}]


def test_replay(tmp_path):
    a=ArtifactStore(tmp_path,'task')
    aid=a.put('op','cat','hello')
    assert a.put('op','cat','hello')==aid
    with pytest.raises(ValueError): a.put('op','cat','changed')
    with pytest.raises(KeyError): ArtifactStore(tmp_path,'other').read(aid)


def test_corruption(tmp_path):
    a=ArtifactStore(tmp_path,'task'); aid=a.put('op','cat','hello')
    with sqlite3.connect(a.path) as db: db.execute('UPDATE artifacts SET content=?',(b'bad',))
    with pytest.raises(ValueError): a.read(aid)


def test_escape(tmp_path):
    root=tmp_path/'root'; root.mkdir(); outside=tmp_path/'outside'; outside.mkdir()
    try: (root/'artifacts').symlink_to(outside,target_is_directory=True)
    except OSError: pytest.skip('Symlink permission unavailable')
    with pytest.raises(ValueError): ArtifactStore(root,'task')
    assert not list(outside.iterdir())

@pytest.mark.parametrize('start,length',[(-1,1),(0,0),(0,10001),(True,1)])
def test_range(tmp_path,start,length):
    a=ArtifactStore(tmp_path,'task'); aid=a.put('op','cat','hello')
    with pytest.raises(ValueError): a.read(aid,start,length)
