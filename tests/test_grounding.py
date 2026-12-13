from types import SimpleNamespace
from harness.grounding import control_facts, control_issues


def test_exact_offsets_and_report():
    e = SimpleNamespace(source_ref='data/retrieval_experiments.md', start_line=2064, quote='\nheader\nexperiment\ncounts\nmetrics\nadvice\nCONTROL-B: relevance labels use grades 0 through 3.')
    facts = control_facts([e,e])
    assert facts['B'][1] == 2070
    assert any('CONTROL-B' in x for x in control_issues('CONTROL-B: fixed seeds', facts))
    assert not any('CONTROL-B' in x for x in control_issues('retrieval_experiments.md:2070 CONTROL-B: relevance labels use grades 0 through 3.', facts))
