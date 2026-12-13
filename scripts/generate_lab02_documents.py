"""Generate synthetic controlled IR experiments, not empirical research claims."""
from pathlib import Path
import json

def generate(root):
    root=Path(root); root.mkdir(parents=True,exist_ok=True)
    pages=[]; facts={1:'CONTROL-A: collection contains 12000 synthetic records.',130:'CONTROL-B: relevance labels use grades 0 through 3.',260:'CONTROL-C: evaluation cutoff is 20.',390:'CONTROL-D: latency budget is 80 milliseconds.',520:'CONTROL-E: holdout queries must never tune parameters.'}
    for p in range(1,521):
        relevant=10+p%17; retrieved=20+p%11; tp=min(relevant,retrieved,5+p%13)
        pages.append(f'=== PAGE {p} ===\nSynthetic retrieval experiment {p}\nQuery family {p%23}; relevant documents {relevant}; retrieved documents {retrieved}; relevant retrieved {tp}.\nPrecision = {tp}/{retrieved} = {tp/retrieved:.4f}; recall = {tp}/{relevant} = {tp/relevant:.4f}.\nCompare lexical ranking and semantic retrieval using identical relevance labels. A larger candidate set may improve recall while increasing latency. These calculated examples are not measured system performance.\n{facts.get(p,"Audit: report both denominator values before comparing metrics.")}\n')
    (root/'retrieval_experiments.md').write_text('\n'.join(pages),encoding='utf-8')
    (root/'evaluation_protocol.md').write_text('# Evaluation protocol\nUse held-out queries. Report precision, recall and latency separately. Do not infer causation from synthetic examples.\n',encoding='utf-8')
    (root/'ranking_limitations.md').write_text('# Ranking limitations\nBM25 depends on lexical overlap. Dense retrieval may miss exact identifiers. Compare on identical queries and relevance judgments.\n',encoding='utf-8')
    (root/'control_facts.json').write_text(json.dumps(facts,indent=2),encoding='utf-8')

if __name__=='__main__': generate('workspace/data/lab02_research')
