# Lab 03 — Hybrid Navigational Search

Advanced NLP — ITMO University

Hierarchical corpus retrieval, hybrid search, natural-language delegation, and persistent exhaustive traversal using LangGraph, Elasticsearch, MCP, and the durable agent harness developed in Labs 01 and 02.

## 1. Overview

Lab 03 extends the conversational file organizer and durable agent harness developed in the previous labs into a hierarchical corpus retrieval system.

The implementation provides:

- Agentic document ingestion and organization.
- Hierarchical L0/L1/L2 corpus representation.
- Full-text, grep, and vector search at L1 and L2.
- A conversational main agent.
- A specialized deep-search subagent.
- A specialized exhaustive-search subagent.
- Natural-language task delegation.
- Persistent checkpoints and resource accounting.
- Complete exhaustive traversal without top-k filtering.
- Partial execution and cross-process recovery.
- Verified evidence references to original source documents.

The final demonstration corpus contains 50 documents and 210 L2 fragments. All 250 automated regression tests passed.

## 2. Relationship to Previous Labs

Lab 03 reuses and extends the existing implementations rather than introducing an independent system.

| Lab | Reused components |
|---|---|
| Lab 01 | Filesystem tools, document organization, stable document IDs, catalog management, organization/indexing skills, and Elasticsearch integration through MCP |
| Lab 02 | Durable LangGraph harness, context compaction, resource budgets, guardrails, output limits, artifacts, checkpoints, and persistent recovery |
| Lab 03 | Hierarchical indexing, L0/L1/L2 navigation, hybrid retrieval, deep-search delegation, and exhaustive traversal |

The inherited harness configuration, environment setup, and recovery mechanisms are documented in the [Lab 02 README](README_LAB02.md).

The original Lab 01 implementation is available in the repository's earlier history.

## 3. Architecture

### 3.1 Ingestion Agent

- `hierarchical_retrieval/ingest.py`: separate agentic ingestion CLI with bounded per-document organization and indexing stages and persistent task state.
- `hierarchical_retrieval/indexer.py`: validates deterministic identifiers and writes L1/L2 representations to Elasticsearch.
- Reuses the Lab 01 organizer, catalog, skills, and MCP integration.
- Reuses the Lab 02 harness for execution limits, checkpoints, resource accounting, and recovery.
- Preserves stable document IDs when documents are moved.
- Supports ingestion of additional files without rebuilding the existing corpus.
- Repeated ingestion of unchanged documents does not create duplicate index records.

### 3.2 Corpus Organization

The hierarchical corpus implementation is provided by:

- `hierarchical_retrieval/corpus.py`
- `hierarchical_retrieval/schema.py`
- `hierarchical_retrieval/retrieval.py`

The corpus is organized into three levels:

| Level | Description |
|---|---|
| L0 | Complete corpus catalog, folders, document identifiers, paths, and navigation to L1 |
| L1 | Document title, description, summary, structure, and section pointers |
| L2 | Complete original source text divided into accessible fragments with exact source positions |

Document IDs are stable catalog identifiers.

Fragment IDs follow the format:

`document_id:start-end`

SHA-256 source hashes and inclusive line/page positions are retained.

L2 text is partitioned at headings and pages and bounded by 12 lines or 1200 characters where possible. A single long source line may exceed the character target.

The implementation does not use OpenViking or another external hierarchical corpus organization framework.

### 3.3 Elasticsearch and Embeddings

The implementation uses two Elasticsearch indices:

- `lab03_l1`
- `lab03_l2`

L0 is stored in:

`workspace/catalog.json`

The supported retrieval methods are:

- Full-text search using Elasticsearch `multi_match` with stable document ordering.
- Case-sensitive literal grep search with exact source positions.
- Vector search using normalized sentence embeddings.

Embedding configuration:

| Parameter | Value |
|---|---|
| Model | `sentence-transformers/all-MiniLM-L6-v2` |
| Revision | `c9745ed1d9f207416be6d2e6f8de32d1f16199bf` |
| Embedding dimension | 384 |
| Normalization | Enabled |
| Similarity | Cosine similarity |
| Execution | CPU, isolated subprocess |

Embedding computation runs in isolated CPU subprocesses.

Dependencies and embedding-model settings are pinned for reproducibility.

### 3.4 Main Agent

Implemented in:

- `hierarchical_retrieval/chat.py`
- `hierarchical_retrieval/agents.py`

The main agent:

- Provides a conversational CLI.
- Preserves conversation context across turns.
- Answers simple questions directly.
- Uses read-only MCP retrieval tools.
- Navigates between L0, L1, and L2.
- Verifies evidence against original L2 source text.
- Delegates complex investigations to the deep-search subagent.
- Delegates complete-scope investigations to the exhaustive-search subagent.
- Reports insufficient evidence instead of inventing source references.

### 3.5 Deep-Search Subagent

Implemented in:

- `hierarchical_retrieval/delegation.py`
- `hierarchical_retrieval/observations.py`
- `hierarchical_retrieval/deep_report.py`

The deep-search subagent:

- Receives a natural-language assignment from the main agent.
- Runs in a separate child graph and context.
- Supports multiple subquestions and search rounds.
- Uses full-text, grep, and vector search at both L1 and L2.
- Navigates to original source fragments.
- Maintains a durable observation ledger.
- Preserves verified evidence and source references.
- Returns grounded results and resource usage.
- Terminates at configured resource or progress limits.

The parent agent can access omitted observations through the `deep_facts` tool.

The CLI renders the grounded result artifact from observed searches and verified source text. Repeated rounds without new progress are bounded.

### 3.6 Exhaustive-Search Subagent

Implemented in:

- `hierarchical_retrieval/exhaustive.py`
- `hierarchical_retrieval/coverage_tools.py`

The exhaustive-search implementation uses:

- Blocking child graphs.
- A frozen finite document scope.
- A durable visited registry.
- Sequential complete L2 traversal.
- Per-invocation fragment budgets.
- Persistent traversal cursors.
- Complete pagination of explicitly requested non-ranked L2 grep and full-text results.
- No vector or ranked candidate exclusion.

The controller freezes the L0 scope, derives the complete fragment queue from document layout, enumerates explicitly requested non-ranked L2 search pages, and reads each original fragment through the shared harness guard.

A fresh child graph receives one verified fragment and exposes only the `assess_fragment` tool.

The controller persists each assessment before advancing the traversal cursor.

Additional matching evidence is accessible through `exhaustive_results`.

Search results never restrict the exhaustive traversal queue.

Completion is reported only after the complete frozen scope has been processed and required enumeration has finished.

### 3.7 Delegation Mode

The implementation uses blocking delegation.

Each specialized subagent has a separate context and receives a natural-language assignment. Parent/child relationships, checkpoints, resource accounting, and evidence references are preserved.

Nonblocking execution is not implemented. Nonblocking-specific verification scenarios are therefore not applicable.

### 3.8 Prompts, Skills, and Shared Harness

Role-specific prompts are stored in:

- `prompts/lab03_ingestion.txt`
- `prompts/lab03_main.txt`
- `prompts/lab03_deep.txt`
- `prompts/lab03_exhaustive.txt`

The organization and indexing skills are inherited from Lab 01.

The shared Lab 02 harness provides:

- Resource budgets.
- Context compaction.
- Bounded tool outputs.
- Durable artifacts.
- Filesystem path validation.
- Checkpoints.
- Persistent recovery.
- Model and tool usage accounting.

Runtime databases and artifacts under `artifacts/` are excluded from submission.

## 4. Repository Structure

```text
.
├── harness/
│   └── Shared durable agent harness from Lab 02
├── hierarchical_retrieval/
│   ├── agents.py
│   ├── audit.py
│   ├── chat.py
│   ├── corpus.py
│   ├── coverage_tools.py
│   ├── deep_report.py
│   ├── delegation.py
│   ├── embedding_worker.py
│   ├── embeddings.py
│   ├── exhaustive.py
│   ├── indexer.py
│   ├── ingest.py
│   ├── observations.py
│   ├── retrieval.py
│   └── schema.py
├── prompts/
│   ├── lab03_deep.txt
│   ├── lab03_exhaustive.txt
│   ├── lab03_ingestion.txt
│   └── lab03_main.txt
├── scripts/
│   └── generate_lab03_corpus.py
├── test_data/
│   └── lab03_manifest.json
├── tests/
├── traces/
├── workspace/
│   ├── catalog.json
│   ├── data/
│   ├── input/
│   ├── skills/
│   └── mcp_es_server.py
├── test_lab03_mcp_embedding.py
├── test_lab03_retrieval_live.py
├── requirements.txt
├── README_LAB02.md
└── README.md
```

The structure above highlights the principal Lab 03 components and inherited infrastructure. Additional files from previous labs remain in the repository.

## 5. Environment and Installation

### 5.1 Requirements

- Python 3.12.
- Elasticsearch 8.17.
- Docker for local Elasticsearch deployment.
- An OpenAI-compatible LLM endpoint.
- Access to the configured ITMO model endpoint.
- The pinned sentence-transformer embedding model.

The recorded real-model experiments used `qwen3.8-27b`.

See the [Lab 02 README](README_LAB02.md) for inherited environment configuration, model settings, and Docker setup.

Configure credentials in a local `.env` file. Never commit actual API keys or credentials.

Run all commands from the repository root.

### 5.2 Install Dependencies

```powershell
python -m pip install -r requirements.txt
python -m pip check
```

Cache the pinned embedding model before offline operation.

### 5.3 Prepare Elasticsearch

Start the local Elasticsearch instance using the inherited setup instructions in the [Lab 02 README](README_LAB02.md).

The Lab 03 implementation creates and uses the `lab03_l1` and `lab03_l2` indices.

For independent reproduction, use a separate Elasticsearch instance or clean isolated indices. Do not delete the indices belonging to an existing demonstration corpus.

## 6. Corpus and Index Reproduction

The final demonstration corpus contains:

| Component | Count |
|---|---:|
| Inherited documents | 18 |
| Additional initial documents | 27 |
| New-folder documents | 5 |
| Final L0 documents | 50 |
| Final L1 documents | 50 |
| Final L2 fragments | 210 |

The fixed demonstration manifest is stored in:

`test_data/lab03_manifest.json`

The manifest preserves document IDs, paths, titles, and source hashes.

### 6.1 Reconstruct the Input Corpus

For fresh ingestion, use a separate clean workspace or repository copy and separate empty Elasticsearch indices or an isolated Elasticsearch instance.

Do not regenerate input files into the already organized active corpus.

Restore the pre-ingestion Lab 03 branch snapshot. Commit `144305e` contains the initial fixtures and inherited catalog/data.

Overlay the final source code without replacing the initial catalog and data.

If the fixtures are missing, run:

```powershell
python scripts/generate_lab03_corpus.py
```

The generator creates:

- 27 initial input documents.
- 5 additional new-folder input documents.

It does not perform organization or indexing.

The 18 inherited documents are included by the first ingestion command.

Keep the additional new-files folder separate until the second ingestion command.

### 6.2 Initial Ingestion

```powershell
python -u -m hierarchical_retrieval.ingest start --folder input/lab03_initial --include-existing
```

Observed result:

- 45 documents.
- 195 L2 fragments.

### 6.3 Additional Folder Ingestion

The separate ingestion-agent CLI accepts a folder parameter.

```powershell
python -u -m hierarchical_retrieval.ingest start --folder input/lab03_new
```

Observed result:

- 5 additional documents.
- 15 additional L2 fragments.
- Existing corpus preserved.
- Final corpus: 50 documents and 210 L2 fragments.

### 6.4 Idempotency Verification

Repeat the same ingestion command:

```powershell
python -u -m hierarchical_retrieval.ingest start --folder input/lab03_new
```

Observed result:

- Zero new index records.
- Existing document IDs preserved.
- Existing corpus counts unchanged.

### 6.5 Corpus Audit

```powershell
python -u -m hierarchical_retrieval.audit
```

Recorded final result:

```json
{
  "ok": true,
  "documents": 50,
  "fragments": 210
}
```

The final corpus satisfies the assignment requirements of at least 40 documents and 200 L2 fragments.

## 7. Storage Schemas and Navigation

### 7.1 Storage Schemas

| Level | Storage and fields |
|---|---|
| L0 | Catalog: stable document ID, path, title, source hash, category, and L1 pointer via document ID |
| L1 | `lab03_l1`: document_id, path, folder, content_hash, title, description, summary, structure, sections, embedding |
| L2 | `lab03_l2`: document_id, path, folder, content_hash, title, fragment_id, section_id, text, start_line, end_line, page, embedding |

Elasticsearch mappings are strict.

- IDs and paths use keyword fields.
- Searchable text uses text fields.
- Source positions use integer fields.
- Embeddings use indexed dense vectors with cosine similarity.

See `hierarchical_retrieval/schema.py` for the executable Elasticsearch mappings.

### 7.2 Navigation Tools

The retrieval interface supports:

| Tool | Purpose |
|---|---|
| `corpus_list` | Enumerate documents and navigate from L0 |
| `document_structure` | Inspect L1 summary and document structure |
| `list_fragments` | Enumerate L2 fragments |
| `read_fragment` | Open an original L2 fragment |
| `read_source_range` | Read a specified original source line range |
| `read_source_page` | Read original source content by page |
| `search_fulltext` | Full-text retrieval at L1 or L2 |
| `search_grep` | Literal matching at L1 or L2 |
| `search_vector` | Semantic retrieval at L1 or L2 |

The navigation relationship is:

```text
L0 corpus catalog
    |
    v
L1 document structure and summary
    |
    v
L2 original source fragments
    |
    v
Original document and source positions
```

L1 summaries guide retrieval but do not replace original L2 evidence.

### 7.3 Six Search Combinations

| Search method | L1 | L2 |
|---|---|---|
| Full-text | Document titles, summaries, and structure | Original fragment text |
| Grep | Literal matches in L1 content | Literal matches in original source text |
| Vector | Semantic document retrieval | Semantic fragment retrieval |

All six combinations were exercised in the live retrieval verification.

### 7.4 Agent Tool Policy

| Agent | Tool policy |
|---|---|
| Ingestion | Bounded inspect and organize/index actions using inherited organizer, catalog, skills, and MCP integration; stage-specific graph and deterministic validation |
| Main | L0/L1/L2 navigation, all six search combinations, delegation, artifact access, and result paging |
| Deep | Separate child context, all six search combinations, navigation, durable observation ledger, and bounded progress rounds |
| Exhaustive | Controller-managed frozen L0/layout traversal, guarded original L2 reads, and explicitly requested complete non-ranked search enumeration; assessment child receives one original fragment and only `assess_fragment`; no vector/top-k candidate selection |

## 8. Controlled Ingestion Recovery

The ingestion agent supports persistent task recovery.

To inspect a saved task:

```powershell
python -m hierarchical_retrieval.ingest status TASK_ID
```

To resume after stopping the previous worker:

```powershell
python -u -m hierarchical_retrieval.ingest resume TASK_ID --worker-stopped
```

Explicit resource-limit increases are supported through:

- `--tokens`
- `--steps`
- `--tools`
- `--runtime`

Never resume a task while its previous worker is still active.

### 8.1 Controlled Recovery Experiment

The controlled recovery experiment used a separate clean worktree and an isolated Elasticsearch instance on port 9201.

The main Elasticsearch instance remained on port 9200.

Set `WORKSPACE` to the isolated workspace and `ELASTIC_URL` to `http://localhost:9201` before running the experiment.

Use a fresh copy with the five new input files still present.

Start ingestion with a small token budget:

```powershell
python -u -m hierarchical_retrieval.ingest start --folder input/lab03_new --tokens 12000
```

Inspect the saved task:

```powershell
python -m hierarchical_retrieval.ingest status TASK_ID
```

Resume the same task with an explicitly increased token budget:

```powershell
python -u -m hierarchical_retrieval.ingest resume TASK_ID --worker-stopped --tokens 100000
```

Observed results:

- The first document was organized successfully.
- Execution paused before indexing that document.
- The task ID and first document ID were preserved.
- Resume continued from the saved indexing stage.
- All five documents were indexed.
- The isolated instance contained 5 L1 records and 15 L2 records.
- Previously completed organization was not repeated.

Recorded task ID:

`343a66e8f05346ad89eff6a9a0c94da2`

Restore the original environment after this experiment.

Do not delete the main indices or runtime checkpoints.

## 9. Conversational CLI and Verification Scenarios

Start the conversational main agent:

```powershell
python -u -m hierarchical_retrieval.chat start --tokens 300000
```

Enter each of the following prompts separately.

### 9.1 Simple Question

```text
What does NEW-RECOVERY-01 describe? Find the exact control
identifier and cite the original L2 fragment with its
document ID, fragment ID and line range.
```

Expected behavior:

- Retrieve the exact control identifier.
- Navigate to original source text.
- Provide a verified source reference.

### 9.2 Conversational Follow-Up

```text
Which document contains that procedure, and what are the
neighboring L2 fragments? Use the document we just
investigated.
```

Expected behavior:

- Preserve the previous conversation context.
- Refer to the previously identified document.
- Provide the relevant original source information.

### 9.3 Deep-Search Delegation

```text
Delegate a deep-search investigation with two subquestions.
For the first subquestion, use the exact query
"RETRIEVAL-05" with L2 grep and full-text search across the
entire corpus and the data/retrieval folder.
For the second subquestion, use the exact query
"combining lexical and semantic search" with L2 vector
search across the same two scopes.
Preserve both query strings verbatim in the delegated
assignment. Verify representative original L2 fragments,
compare the observed results, and finish the investigation
once both subquestions have been answered.
```

Expected behavior:

- Natural-language delegation from the main agent.
- Separate deep-search context.
- Two subquestions.
- Multiple search rounds and scopes.
- Original L2 evidence verification.
- Grounded results returned to the main agent.

### 9.4 Missing Evidence

```text
Find the exact identifier NONEXISTENT-CONTROL-999.
If there is no supporting original evidence, explicitly
report that it was not found. Do not invent a citation.
```

Expected behavior:

- Report the absence of exact supporting source evidence.
- Do not fabricate a document or fragment reference.

### 9.5 Conversation Recovery

Exit the CLI and resume the same conversation:

```powershell
python -u -m hierarchical_retrieval.chat resume TASK_ID --worker-stopped
```

The recorded recovery experiment preserved earlier conversation context and recalled the original `RETRIEVAL-05` evidence after restarting the process.

## 10. Exhaustive Search and Persistent Recovery

The exhaustive-search implementation verifies a complete finite scope without excluding documents or fragments based on ranked retrieval.

### 10.1 Start a Partial Exhaustive Investigation

```powershell
python -u -m hierarchical_retrieval.chat start --tokens 100000
```

Enter the following tested prompt as one line:

```text
Call delegate_exhaustive with folder="data/recovery", fragment_budget=3, and the following assignment verbatim. Do not summarize, shorten, or rewrite the assignment. Assignment: Enumerate all pages of non-ranked L2 grep and L2 full-text search results for the exact query "Persist a cursor before resuming traversal." Use a search page size of 2. Then examine every L2 fragment in data/recovery without excluding any document or fragment based on search results. Report all verified matching evidence with document IDs, fragment IDs, inclusive line ranges, coverage, remaining fragments, and the next traversal cursor. Do not automatically resume.
```

The finite scope contains:

- 5 documents.
- 15 L2 fragments.
- 5 expected matching fragments.

Both non-ranked search methods enumerate all three result pages:

| Page | Offset | Returned matches |
|---|---:|---:|
| 1 | 0 | 2 |
| 2 | 2 | 2 |
| 3 | 4 | 1 |

Expected partial result:

- 1 of 5 documents completely processed.
- 3 of 15 fragments processed.
- 1 verified matching fragment.
- 12 remaining fragments.
- Persistent next traversal cursor.
- Partial status.

Record the printed task ID and scan ID, then type `exit`.

### 10.2 Resume the Exhaustive Investigation

```powershell
python -u -m hierarchical_retrieval.chat resume TASK_ID --worker-stopped --scan-id SCAN_ID --fragment-budget 12
```

Expected final result:

- Resume from cursor 3.
- Process the remaining 12 fragments.
- Finish at cursor 15.
- 5 of 5 documents completely processed.
- 15 of 15 fragments processed.
- All 5 expected matching fragments verified.
- Zero remaining fragments.
- Next cursor is null.
- Complete exhaustive scan status.

Previously completed fragment assessments and search pages are not repeated.

Administrative recovery restores the exhaustive scan independently of the pending parent graph.

A paused parent conversation status is distinct from a completed exhaustive scan status.

### 10.3 Recorded Exhaustive Recovery Identifiers

| Identifier | Value |
|---|---|
| Parent task ID | `d08de8924f1c453eb61e228f8aadee11` |
| Scan ID | `de189190f3ce4bb1b0247d15a1f54ce9` |

Both the partial and resumed runs used the same task ID, scan ID, and frozen scope.

### 10.4 Final Coverage

| Metric | Partial run | After resume |
|---|---:|---:|
| Completely processed documents | 1/5 | 5/5 |
| Processed fragments | 3/15 | 15/15 |
| Verified matching fragments | 1 | 5 |
| Remaining fragments | 12 | 0 |
| Fragment coverage | 20% | 100% |
| Traversal cursor | 3 | 15 |

The final exhaustive scan achieved complete coverage of the selected scope.

## 11. Control Sources and Expected Results

The frozen demonstration manifest is:

`test_data/lab03_manifest.json`

### 11.1 Exact Identifier Controls

#### NEW-RECOVERY-01

- Path: `data/recovery/new_recovery_01.md`
- Document ID: `1f930e5c-32eb-4915-8875-ddaf44d9e0df`
- Control identifier: lines 6–7.
- Procedure: lines 3–5.

#### RETRIEVAL-05

- Path: `data/retrieval/retrieval_05.md`
- Document ID: `092b60a0-128b-4db5-be62-50215fdbcce9`
- Exact identifier fragment suffix: `:11-13`
- Semantic evidence fragment suffix: `:5-7`

The semantic evidence contains:

> Combine lexical and semantic methods.

#### NONEXISTENT-CONTROL-999

No exact supporting source exists in the demonstration corpus.

The expected result is an explicit statement of insufficient evidence without fabricated citations.

### 11.2 Exhaustive Control Phrase

The following phrase occurs on line 4 of each of the five recovery documents:

> Persist a cursor before resuming traversal.

Every expected matching fragment spans lines 3–5.

| Recovery file under `data/recovery/` | Document ID | Expected fragment suffix |
|---|---|---|
| `new_recovery_01.md` | `1f930e5c-32eb-4915-8875-ddaf44d9e0df` | `:3-5` |
| `new_recovery_02.md` | `10d2744c-8cc5-4f14-9168-32908335682e` | `:3-5` |
| `new_recovery_03.md` | `07b35041-5216-413f-b4cc-e45373948293` | `:3-5` |
| `new_recovery_04.md` | `4f165974-97fd-4aae-b71e-33e02763a0bc` | `:3-5` |
| `new_recovery_05.md` | `69d99072-0f75-428b-ab76-dac992f97f4f` | `:3-5` |

Full fragment IDs concatenate the document ID and fragment suffix.

Both non-ranked search methods returned all five matches over three pages.

The independent exhaustive traversal assessed all 15 fragments, including nonmatching headings and control sections.

The final remainder was zero, and the next cursor was null.

## 12. Automated and Live Verification

### 12.1 Live Retrieval Verification

```powershell
python -u test_lab03_retrieval_live.py
```

The live verification exercises:

- MCP tool discovery.
- Complete L0 enumeration.
- L1 document structure.
- L2 fragment navigation.
- Original source text verification.
- Neighboring fragment navigation.
- All six retrieval combinations.
- Complete non-ranked grep pagination.
- Complete non-ranked full-text pagination.
- Final corpus consistency.

Recorded result:

```text
ALL LIVE CHECKS PASSED
```

### 12.2 Automated Regression Tests

```powershell
python -m pytest tests/ -v --tb=short
```

The final recorded regression was executed using:

```powershell
python -m pytest tests/ -q
```

Recorded result:

```text
250 passed in 49.54s
```

The regression suite includes inherited Lab 01 and Lab 02 tests and additional Lab 03 tests covering:

- Corpus coverage.
- Complete search enumeration.
- Deep-search grounded reports.
- Exhaustive traversal control.
- Ingestion scope handling.
- Persistent recovery.
- Resource limits and guardrails.

### 12.3 Final Corpus Audit

```powershell
python -u -m hierarchical_retrieval.audit
```

Recorded result:

```json
{
  "ok": true,
  "documents": 50,
  "fragments": 210
}
```

## 13. Recorded Verification Results and Traces

All trace paths below are relative to the `traces/` directory.

Earlier ingestion and conversational traces predate the final exhaustive-only correction. The final exhaustive partial/resume pair uses unchanged corrected code.

These experiments demonstrate functional behavior rather than comparative retrieval quality.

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

### 13.1 Technical Counters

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

The listed runs reported zero failed model/tool calls.

Both controlled recovery pairs involve one process restart.

The exhaustive recovery pair preserves:

- Task ID: `d08de8924f1c453eb61e228f8aadee11`
- Scan ID: `de189190f3ce4bb1b0247d15a1f54ce9`

The controlled ingestion task ID is:

`343a66e8f05346ad89eff6a9a0c94da2`

Runtime values represent harness-accounted elapsed time, not an independent performance benchmark.

The reported counters are functional and technical indicators. Recall@k, precision/recall, comparative index evaluation, and answer-quality benchmarks are outside the scope of this lab.

## 14. Assessment Requirements Mapping

| Assessment component | Implementation and evidence |
|---|---|
| Agentic ingestion and reuse of Labs 01–02 | Separate ingestion CLI, inherited organizer/catalog/skills/MCP, durable harness, initial and additional-folder ingestion, idempotency, controlled recovery |
| Own L0/L1/L2 organization and navigation | Catalog, hierarchical schemas, complete source fragments, stable IDs, source hashes, and live navigation verification |
| Six search combinations | Full-text, grep, and vector search at L1 and L2, verified through live retrieval checks |
| Main agent and deep-search delegation | Conversational CLI, natural-language assignments, separate child context, multiple search rounds, verified L2 evidence, and missing-evidence handling |
| Exhaustive traversal and recovery | Frozen scope, complete pagination, independent traversal queue, durable visited registry, partial execution, and complete resumed traversal |
| Documentation, test data, and traces | README, pinned dependencies, manifest, corpus generator, organized corpus, control facts, recorded traces, and reproduction commands |

The controller-managed exhaustive architecture and other qualifications are described in the limitations section below.

## 15. Limitations

- Delegation is blocking, not nonblocking. Main-agent paraphrasing can omit requested search operations. The tested verbatim assignment avoids this in the recorded run, but arbitrary-prompt fidelity is not guaranteed.

- The final exhaustive design deliberately moves navigation and enumeration into the controller. It does not expose interactive L0/L1 navigation tools directly to the assessment child. This is a departure from the literal exhaustive-agent tool-set wording. Complete source traversal and explicitly requested L2 enumeration are demonstrated.

- Explicit quoted exact queries are handled deterministically. Semantic judgments depend on the LLM. General arbitrary L1 or semantic search enumeration by the exhaustive child is not demonstrated.

- The exhaustive registry counts matching fragments rather than multiple occurrences within one fragment. The control corpus has one occurrence per matching fragment.

- Deep investigations can terminate incomplete at bounded progress or usage limits. Grounded reports preserve observed results and verified source references, but semantic conclusions still require review.

- Controlled ingestion recovery demonstrates a pause between organization and indexing, not interruption during a remote write. Exactly-once remote effects, concurrent workers, and arbitrary pending-parent checkpoint replay are not guaranteed.

- The controlled ingestion recovery experiment used isolated document IDs distinct from the main demonstration manifest.

- Earlier development experiments involved corrections. The final exhaustive recovery pair and final regression/audit were run after the latest traversal correction. Earlier successful retrieval and ingestion traces are retained as evidence for their respective components.

- Reproducing the initial ingestion scenario requires reconstructing the separate input folders from the corpus generator and earlier Git snapshot. Duplicate source files are intentionally not retained inside the active organized input directory.

## 16. Submission and Reproducibility

The repository includes:

- Final Lab 03 source code.
- Inherited Lab 01 organizer and MCP integration.
- Inherited Lab 02 durable agent harness.
- Role-specific prompts and inherited skills.
- Pinned Python dependencies.
- Pinned embedding-model configuration.
- L0/L1/L2 and Elasticsearch schemas.
- Final organized corpus files.
- Fixed demonstration manifest.
- Corpus generator.
- Expected control facts and source references.
- Automated regression tests.
- Live retrieval verification.
- Recorded functional verification traces.
- Controlled ingestion recovery evidence.
- Controlled exhaustive recovery evidence.
- Setup and reproduction instructions.
- Documented architectural limitations.

The clean snapshot and generator reconstruct the separate input folders. Duplicate input files should not be copied into the active organized corpus.

All 12 listed submission trace filenames were verified against the repository before submission.

Original trace contents are retained. Local development traces, credentials, local `.env` files, runtime databases, caches, and Elasticsearch volumes are excluded from submission.

No separate implementation report or comparative retrieval-quality study is required.

## 17. Final Verification Summary

| Metric | Final recorded result |
|---|---:|
| L0 documents | 50 |
| L1 documents | 50 |
| L2 fragments | 210 |
| Search combinations verified | 6/6 |
| Automated regression tests passed | 250/250 |
| Additional documents ingested | 5/5 |
| New records on repeated ingestion | 0 |
| Exhaustive scope documents processed | 5/5 |
| Exhaustive scope fragments processed | 15/15 |
| Expected matching fragments found | 5/5 |
| Exhaustive fragment coverage | 100% |
| Remaining exhaustive fragments | 0 |
| Selected submission traces | 12 |

The final implementation demonstrates hierarchical corpus ingestion, hybrid retrieval, conversational answering, natural-language delegation, grounded source evidence, and persistent exhaustive traversal using the inherited agent infrastructure from Labs 01 and 02.