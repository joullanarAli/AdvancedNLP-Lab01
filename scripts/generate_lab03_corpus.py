"""Create new input fixtures only; the ingestion agent must organize/index them."""
from pathlib import Path
import json
ROOT=Path(__file__).resolve().parents[1]
TOPICS={
 'storage': [('Write-ahead logging','Record changes before applying them','Log replay can repeat external effects'),('Snapshots','Capture a consistent state at a boundary','Snapshots can omit in-flight work'),('Idempotency','Reuse an operation identity across retries','Remote systems may not honor the key'),('Checkpointing','Persist progress and resume from a saved boundary','A checkpoint does not guarantee exactly-once effects'),('Transactions','Commit related writes atomically','Transactions across services need coordination'),('Event sourcing','Reconstruct state from recorded events','Replay cost grows with event history'),('Recovery','Restore durable state after interruption','Uncommitted work may need repetition'),('Concurrency','Use version checks to reject stale writes','Conflicts require reconciliation'),('Artifacts','Keep large outputs outside active context','References must remain resolvable')],
 'retrieval': [('BM25','Rank lexical matches with term frequency saturation','Paraphrases may lack shared words'),('Dense retrieval','Compare semantic vector representations','Exact identifiers may be missed'),('Grep','Match literal text without relevance ranking','Different wording is not matched'),('Pagination','Continue through a stable result order','Changing data can invalidate a cursor'),('Hybrid search','Combine lexical and semantic methods','Candidate selection can omit relevant text'),('Chunking','Split source into addressable parts','Boundary splits can separate related facts'),('Provenance','Link claims to source positions','Changed sources invalidate old positions'),('Evaluation','Compare systems on identical judgments','Synthetic examples are not measured performance'),('Navigation','Follow document structure to original text','Summaries can omit details')],
 'agents': [('Delegation','Assign a natural-language task to a specialist','Subtasks can consume the parent budget'),('Compaction','Preserve useful facts while reducing active context','Summaries can lose details'),('Guardrails','Check constraints before executing actions','Prompt instructions alone cannot enforce limits'),('Tool calling','Expose typed actions to the model','Invalid arguments require validation'),('Evidence','Store exact passages with source references','A citation does not prove a claim is supported'),('Cancellation','Stop new actions after a cancellation signal','In-flight work may not stop immediately'),('Budgeting','Reserve resources before a call','Provider usage can differ from estimates'),('Planning','Decompose a goal into smaller tasks','Plans can become stale'),('Verification','Check completion against explicit conditions','Model confidence is not a coverage proof')]
}
def main():
    expected=[]
    for topic,items in TOPICS.items():
        for i,(title,mechanism,limit) in enumerate(items,1):
            name=f'{topic}_{i:02}.md'
            code=f'{topic.upper()}-{i:02}'
            lines=[f'# {title}', '', 'Synthetic course note for functional testing.', '', '## Mechanism',mechanism+'.','', '## Limitation',limit+'.','', '## Control identifier',f'Control code: {code}.','', '## Example',f'A system using {title.lower()} should record the operation and its outcome.','', '## Verification','Inspect the source evidence before making a conclusion.']
            if topic=='storage': lines[8]+=' STORAGE-AUDIT.'
            folder=ROOT/'workspace'/'input'/'lab03_initial'
            folder.mkdir(parents=True,exist_ok=True)
            p=folder/name
            content='\n'.join(lines)+'\n'
            if p.exists() and p.read_text(encoding='utf-8')!=content: raise ValueError(f'Would overwrite {p}')
            if not p.exists(): p.write_text(content,encoding='utf-8',newline='\n')
            expected.append({'filename':name,'code':code,'line':12,'storage_audit_line':9 if topic=='storage' else None})
    folder=ROOT/'workspace'/'input'/'lab03_new'; folder.mkdir(parents=True,exist_ok=True)
    for i in range(1,6):
        p=folder/f'new_recovery_{i:02}.md'; content=f'# Recovery exercise {i}\n\n## Procedure\nPersist a cursor before resuming traversal.\n\n## Control\nNEW-RECOVERY-{i:02}\n'
        if p.exists() and p.read_text(encoding='utf-8')!=content: raise ValueError(f'Would overwrite {p}')
        if not p.exists(): p.write_text(content,encoding='utf-8',newline='\n')
    out=ROOT/'test_data'/'lab03_expected.json'; out.write_text(json.dumps(expected,indent=2)+'\n',encoding='utf-8')
    print('Prepared 27 initial and 5 new input fixtures; no catalog/index writes.')
if __name__=='__main__': main()
