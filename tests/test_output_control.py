import pytest
from harness.artifacts import ArtifactStore
from harness.output_control import OutputController,ToolOutput,OutputLimitError
from harness.task import TaskLimits


def test_aggregate(tmp_path):
    a=ArtifactStore(tmp_path,'task'); c=OutputController(a,TaskLimits())
    outputs=[ToolOutput(str(i),'cat','😀'*3000+'END') for i in range(4)]
    results=c.bound_step(outputs)
    assert sum(r['tokens'] for r in results)<=4000
    assert all(r['tokens']<=1500 and r['offloaded'] for r in results)
    for r in results: assert a.read(r['artifact_id'],3000,3)['text']=='END'
    assert c.bound_step(outputs)==results


def test_small(tmp_path):
    c=OutputController(ArtifactStore(tmp_path,'task'),TaskLimits())
    r=c.bound_step([ToolOutput('1','cat','hello')])[0]
    assert not r['offloaded'] and r['text'].endswith('hello')


def test_impossible(tmp_path):
    a=ArtifactStore(tmp_path,'task'); c=OutputController(a,TaskLimits(max_tool_output_tokens=10,max_step_output_tokens=10))
    with pytest.raises(OutputLimitError): c.bound_step([ToolOutput('1','cat','hello')])
    aid=a.put('1','cat','hello'); assert a.read(aid)['text']=='hello'
