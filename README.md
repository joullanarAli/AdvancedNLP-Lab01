# Lab 03 â€” Hierarchical corpus retrieval and delegated research

Advanced NLP, ITMO University. Extends the Lab 01 organizer/catalog/MCP and Lab 02 durable LangGraph harness. See README_LAB02.md for inherited harness setup and constraints.

## Architecture

- `lab03/ingest.py`: separate agentic ingestion CLI; bounded per-document organize/index stages; persistent task state. `lab03/indexer.py` validates deterministic IDs and writes L1/L2 to Elasticsearch.
- `lab03/corpus.py`, `schema.py`, `retrieval.py`: L0 catalog, L1 document description/summary/section pointers, L2 complete original text fragments. IDs are stable catalog document IDs and `document_id:start-end`; SHA-256 source hashes and inclusive line/page positions are retained. L2 is partitioned at headings/pages and bounded by 12 lines/1200 characters where possible (a single long line can exceed the character target).
- Elasticsearch indices `lab03_l1`, `lab03_l2`; L0 is `workspace/catalog.json`. Fulltext uses ES multi_match with stable document order, grep is case-sensitive literal substring per line, vector uses normalized 384-dimensional MiniLM embeddings (`sentence-transformers/all-MiniLM-L6-v2`, revision `c9745ed1d9f207416be6d2e6f8de32d1f16199bf`). Embedding runs in isolated CPU subprocesses. No external hierarchical retrieval framework.
- `lab03/chat.py`, `agents.py`: main conversational graph, read-only MCP retrieval, exact L2 evidence verification. Main/deep have corpus_list, document_structure, list_fragments, read_fragment, read_source_range/page and fulltext/grep/vector on both levels.
- `lab03/delegation.py`, `observations.py`: blocking deep child graph, separate thread/context, natural-language assignment, durable exact observations and verified L2 references. Parent can page omitted observations via deep_facts. The CLI renders the grounded result artifact from observed searches and verified source text; repeated no-progress rounds are bounded.
- `lab03/exhaustive.py`, `coverage_tools.py`: blocking exhaustive child graphs, frozen finite scope, durable visited registry, sequential complete L2 traversal, per-invocation fragment budget, no vector or ranked candidate exclusion. The controller freezes the L0 scope, derives the complete fragment queue from document layout, enumerates explicitly requested non-ranked L2 grep/full-text pages and reads each original fragment through the shared guard. A fresh child graph receives one verified fragment and exposes only assess_fragment; the controller persists the assessment before advancing. Additional hits are accessible via exhaustive_results. Search results never restrict the traversal queue.
- `prompts/lab03_*.txt`: role-specific instructions. Shared harness enforces budgets, context compaction, bounded outputs/artifacts, path checks, checkpoints and accounting. Runtime databases under artifacts/ are not submission files. Blocking delegation is intentional; nonblocking verification is not applicable.

## Setup and reproduction

Use Python 3.12, pinned requirements, Elasticsearch 8.17 and the ITMO OpenAI-compatible endpoint configured in local `.env` (never commit credentials). See inherited README for environment and Docker setup. Cache the pinned embedding model before offline operation. Run from repository root.

```powershell
python -m pip install -r requirements.txt
python -m pip check
```

For fresh ingestion use a separate clean workspace/repository copy and separate empty Elasticsearch indices/instance; do not regenerate input into the already organized active corpus. Restore the pre-ingestion Lab 03 branch snapshot (commit `144305e` contains initial fixtures; retain its inherited catalog and data), overlay final source code without replacing the initial catalog/data, and run `python scripts/generate_lab03_corpus.py` if fixtures are missing. The generator creates 27 initial and 5 new input fixtures without indexing. Existing 18 inherited documents are included by the first command. Keep new folder separate until the second command.

```powershell
python -u -m lab03.ingest start --folder input/lab03_initial --include-existing
python -u -m lab03.ingest start --folder input/lab03_new
python -u -m lab03.ingest start --folder input/lab03_new
python -u -m lab03.audit
python -u test_lab03_retrieval_live.py
python -m pytest tests/ -v --tb=short
```

Ingestion recovery: stop the worker, inspect `python -m lab03.ingest status TASK_ID`, then `python -u -m lab03.ingest resume TASK_ID --worker-stopped`. Explicit increases use `--tokens`, `--steps`, `--tools`, `--runtime`. Never resume a live worker. The controlled recovery experiment used a separate clean worktree and Elasticsearch instance on port 9201 (the main instance remained on 9200). Set WORKSPACE to the isolated workspace and ELASTIC_URL to http://localhost:9201 before running the following commands. Use a fresh copy with the five new input files still present:

```powershell
python -u -m lab03.ingest start --folder input/lab03_new --tokens 12000
python -m lab03.ingest status TASK_ID
python -u -m lab03.ingest resume TASK_ID --worker-stopped --tokens 100000
```

The observed pause occurred after organizing the first document and before indexing it. Resume preserved its ID and stage, indexed all five documents and produced 5 L1 / 15 L2 records in the isolated instance. Restore the original environment after this experiment. Do not delete the main indices or runtime checkpoints.


## Conversational scenarios

```powershell
python -u -m lab03.chat start --tokens 300000
```

Enter each prompt separately:

1. What does NEW-RECOVERY-01 describe? Find the exact control identifier and cite the original L2 fragment with its document ID, fragment ID and line range.
2. Which document contains that procedure, and what are the neighboring L2 fragments? Use the document we just investigated.
3. Delegate a deep-search investigation with two subquestions. For the first subquestion, use the exact query "RETRIEVAL-05" with L2 grep and full-text search across the entire corpus and the data/retrieval folder. For the second subquestion, use the exact query "combining lexical and semantic search" with L2 vector search across the same two scopes. Preserve both query strings verbatim in the delegated assignment. Verify representative original L2 fragments, compare the observed results, and finish the investigation once both subquestions have been answered.
4. Find the exact identifier NONEXISTENT-CONTROL-999. If there is no supporting original evidence, explicitly report that it was not found. Do not invent a citation.

Exit and resume a conversation with `python -u -m lab03.chat resume TASK_ID --worker-stopped`.

## Exhaustive search and persistent recovery

```powershell
python -u -m lab03.chat start --tokens 100000
```

Enter the following tested prompt as one line:

> Call delegate_exhaustive with folder="data/recovery", fragment_budget=3, and the following assignment verbatim. Do not summarize, shorten, or rewrite the assignment. Assignment: Enumerate all pages of non-ranked L2 grep and L2 full-text search results for the exact query "Persist a cursor before resuming traversal." Use a search page size of 2. Then examine every L2 fragment in data/recovery without excluding any document or fragment based on search results. Report all verified matching evidence with document IDs, fragment IDs, inclusive line ranges, coverage, remaining fragments, and the next traversal cursor. Do not automatically resume.

Record the printed task and scan IDs, type `exit`, and run:

```powershell
python -u -m lab03.chat resume TASK_ID --worker-stopped --scan-id SCAN_ID --fragment-budget 12
```

Expected: both searches enumerate offsets 0, 2, 4 (2+2+1 results); partial coverage 1/5 documents, 3/15 fragments, one match; resume at cursor 3 and finish at cursor 15 with 5/5 documents and five matches. No repeated search pages or completed fragment assessments. Administrative recovery restores the scan independently of the pending parent graph. Parent conversation status paused is distinct from scan completion.

## Recorded verification results

Trace paths below are relative to `traces/`. Earlier ingestion and conversational traces predate the final exhaustive-only correction; the final exhaustive pair uses unchanged corrected code. These are functional experiments, not retrieval-quality benchmarks.

| Scenario | Observed result | Trace filename |
|---|---|---|
| Initial ingestion | 45 documents, 195 L2 fragments | `lab03_initial_ingestion.txt` |
| Additional folder | 5 documents, 15 fragments | `lab03_new_folder_ingestion.txt` |
| Repeat unchanged | Zero new records | `lab03_idempotency.txt` |
| Controlled ingestion pause | First document organized; token budget pause | `lab03_controlled_ingestion_start.txt` |
| Controlled ingestion resume | All five documents indexed; same task and first document ID | `lab03_controlled_ingestion_resume.txt` |
| Navigation and six retrieval combinations | Live checks passed | `lab03_retrieval_verification.txt` |
| Simple answer, follow-up, deep delegation, absent identifier | Verified original evidence and both deep subquestions | `lab03_chat_20261214_212854_572129.txt` |
| Conversation restart | Original RETRIEVAL-05 evidence recalled | `lab03_chat_20261214_194739_872448.txt` |
| Final partial exhaustive | Six search pages, 3/15 fragments, one match | `lab03_chat_20261214_214027_744512.txt` |
| Final resumed exhaustive | 15/15 fragments, five matches | `lab03_chat_20261214_214206_952600.txt` |
| Final corpus audit | 50 documents, 210 fragments | `lab03_final_audit.txt` |
| Final regression | 250 passed in 49.54 seconds | `lab03_final_tests.txt` |

### Technical counters

| Experiment | Input tokens | Output tokens | Total tokens | LLM calls | Tool calls | Compactions | Accounted seconds |
|---|---:|---:|---:|---:|---:|---:|---:|
| New-folder ingestion | 15114 | 1708 | 16822 | 20 | 20 | 0 | 70.639 |
| Idempotency | 7639 | 905 | 8544 | 10 | 10 | 0 | 18.312 |
| Controlled ingestion pause | 2157 | 184 | 2341 | 3 | 3 | 0 | 2.126 |
| Controlled ingestion resume (increment) | 13614 | 1572 | 15186 | 18 | 18 | 0 | 75.330 |
| Controlled ingestion total | 15771 | 1756 | 17527 | 21 | 21 | 0 | 77.456 |
| Final exhaustive partial (parent inclusive) | 5001 | 621 | 5622 | 4 | 13 | 0 | 21.390 |
| Final exhaustive resume (increment) | 10112 | 1705 | 11817 | 12 | 24 | 0 | 33.344 |
| Final exhaustive total | 15113 | 2326 | 17439 | 16 | 37 | 0 | 54.734 |

The listed runs reported zero failed model/tool calls. Both controlled recovery pairs involve one process restart. The exhaustive pair preserves task ID `d08de8924f1c453eb61e228f8aadee11` and scan ID `de189190f3ce4bb1b0247d15a1f54ce9`. The controlled ingestion task ID is `343a66e8f05346ad89eff6a9a0c94da2`. Runtime is the harness-accounted elapsed time, not an independent benchmark.

### Control sources and expected results

The frozen demonstration manifest is `test_data/lab03_manifest.json`. Final L0/L1 document count is 50; L2 count is 210. The initial 45-document corpus had 195 fragments; adding the separate five-file folder brings the final corpus above both assignment minima.

- NEW-RECOVERY-01: `data/recovery/new_recovery_01.md`, control identifier at lines 6â€“7, document `1f930e5c-32eb-4915-8875-ddaf44d9e0df`. The procedure is at lines 3â€“5.
- RETRIEVAL-05: `data/retrieval/retrieval_05.md`, document `092b60a0-128b-4db5-be62-50215fdbcce9`, exact identifier fragment `:11-13`; semantic evidence `:5-7` contains "Combine lexical and semantic methods."
- NONEXISTENT-CONTROL-999: no exact supporting source; no fabricated citation.
- Exhaustive phrase: "Persist a cursor before resuming traversal." occurs on line 4 of each of the five recovery files. Every expected matching fragment spans lines 3â€“5.

| Recovery file (under data/recovery/) | Document ID | Expected fragment suffix |
|---|---|---|
| new_recovery_01.md | 1f930e5c-32eb-4915-8875-ddaf44d9e0df | :3-5 |
| new_recovery_02.md | 10d2744c-8cc5-4f14-9168-32908335682e | :3-5 |
| new_recovery_03.md | 07b35041-5216-413f-b4cc-e45373948293 | :3-5 |
| new_recovery_04.md | 4f165974-97fd-4aae-b71e-33e02763a0bc | :3-5 |
| new_recovery_05.md | 69d99072-0f75-428b-ab76-dac992f97f4f | :3-5 |

Full fragment IDs concatenate document ID and suffix. Both non-ranked searches returned all five matches over three pages; the independent traversal assessed all 15 fragments, including nonmatching headings and controls. Final remainder is zero and next cursor is null.

## Storage and agent tool policy

| Level | Storage and fields |
|---|---|
| L0 | Catalog: stable document ID, path, title, source hash, category and L1 pointer via document ID |
| L1 | `lab03_l1`: document_id, path, folder, content_hash, title, description, summary, structure, sections, embedding |
| L2 | `lab03_l2`: document_id, path, folder, content_hash, title, fragment_id, section_id, text, start_line, end_line, page, embedding |

Elasticsearch mappings are strict; IDs and paths are keyword fields, searchable text uses text fields, positions use integers and embeddings are indexed dense vectors with cosine similarity. See `lab03/schema.py` for the executable mapping.

| Agent | Tool policy |
|---|---|
| Ingestion | Bounded inspect and organize/index actions using inherited organizer/catalog/skills and MCP integration; stage-specific graph and deterministic validation |
| Main | L0/L1/L2 navigation; all six search combinations; delegation, artifact access and result paging |
| Deep | Separate child context, all six search combinations and navigation, durable observation ledger and bounded progress rounds |
| Exhaustive | Controller-managed frozen L0/layout traversal, guarded original L2 reads and explicitly requested complete non-ranked search enumeration; assessment child receives one original fragment and only assess_fragment; no vector/top-k candidate selection |

## Limitations

- Delegation is blocking, not nonblocking. Main-agent paraphrasing can omit requested search operations; the tested verbatim assignment avoids this in the recorded run, but arbitrary-prompt fidelity is not guaranteed.
- The final exhaustive design deliberately moves navigation and enumeration into the controller. It does not expose interactive L0/L1 navigation tools directly to the assessment child. This is a departure from the literal exhaustive-agent tool-set wording; complete source traversal and requested L2 enumeration are demonstrated. Explicit quoted exact queries are handled deterministically; semantic judgments depend on the LLM. General arbitrary L1/semantic search enumeration by the exhaustive child is not demonstrated.
- The registry counts matching fragments, not multiple occurrences within one fragment. The control corpus has one occurrence per matching fragment.
- Deep investigations can terminate incomplete at bounded progress/usage limits. Grounded reports preserve observed results and verified source references; semantic conclusions still require review.
- Controlled ingestion recovery demonstrates a pause between organization and indexing, not interruption during a remote write. Exactly-once remote effects, concurrent workers and arbitrary pending-parent checkpoint replay are not guaranteed. The controlled recovery used isolated document IDs distinct from the main manifest.
- Earlier development experiments involved corrections. The final exhaustive pair and final regression/audit were run after the latest traversal correction; the earlier successful retrieval and ingestion traces are retained as evidence for their respective components.

## Submission and reproducibility checklist

Keep the final source, inherited Labs 1â€“2 code, prompts/skills, pinned requirements, corpus files, manifest, generator and expected controls, and the trace files listed above. The clean snapshot and generator reconstruct the separate input folders; do not copy duplicate inputs into the active organized corpus. Keep the original trace contents and exclude credentials, local .env, runtime databases, caches and Elasticsearch volumes. The trace filenames inherited from the earlier README should be checked against the actual repository before submission. No separate quality report is required.

