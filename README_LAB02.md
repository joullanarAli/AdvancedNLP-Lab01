# Lab 02 — Durable agent harness
This repository branch contains the implementation of Lab 02 for the Advanced NLP course at ITMO University.

The implementation builds upon Lab 01, extending the conversational file organizer with long-running document analysis, independent web research, automatic context compaction, resource budgets, execution guardrails and persistent task recovery.

> This document describes the inherited Lab 02 implementation.
> The original Lab 02 experimental traces and outputs are available
> in the [Lab 02 branch](https://github.com/joullanarAli/AdvancedNLP-Lab01/tree/lab02/traces).

The original Lab 01 implementation is available in the corresponding repository branch.
## Overview and architecture

Lab 02 extends the Lab 01 library ReAct agent with bounded context, durable research progress, selective document access, independent web discovery and code-level resource enforcement. The original CLI, catalog, skills and Elasticsearch MCP server remain available. The durable runner uses LangGraph `create_react_agent` (v2), a pre-model hook, a guarded model boundary and wrapped tools, rather than a custom ReAct loop.

```mermaid
flowchart TD
    U[Task goal and desired result] --> R[Durable runner]
    R --> A[Library ReAct agent]
    A --> H[Context hook and model budget]
    H --> L[ITMO model]
    A --> T[Guarded tools]
    T --> D[Selective documents and legacy MCP tools]
    T --> W[Web discovery and fetch]
    T --> O[Bounded outputs and artifacts]
    H --> S[(SQLite task state)]
    T --> S
    A --> C[(SQLite graph checkpoints)]
    O --> F[(Full artifacts)]
    A --> V[Candidate report and human review]
```

| Module | Responsibility |
|---|---|
| `harness/task.py`, `state_store.py` | Validated task contract, lifecycle, durable state, events and operation keys |
| `budget.py`, `guardrails.py` | Reservations, reconciliation, path checks, timeouts, retries and cancellation |
| `integrated.py`, `compaction.py` | Library agent integration, context checks, automatic compaction and tool wrapping |
| `artifacts.py`, `output_control.py`, `token_counter.py` | Full output storage, bounded previews and conservative estimates |
| `documents.py`, `grounding.py` | Selective reads, search, source hashes, line/page provenance and exact control facts |
| `web_research.py`, `web_text.py` | Discovery, persistent URL queue, bounded fetch, readable text and verified quotations |
| `research_phase.py`, `completion.py`, `review.py` | Evidence-based synthesis, structural validation and explicit approval |
| `run_task.py`, `task_cli.py` | Execution, status, resume and administrative lifecycle commands |

## Setup and reproduction

Use the installation instructions above, Python 3.12 and the pinned `requirements.txt`. For Lab 02 set `ELASTIC_INDEX=lab02_excerpts` in the local `.env`, keeping Lab 01 data separate. Configure `TAVILY_API_KEY` locally for the search provider, along with the ITMO credentials. Never commit credentials. The live MCP adapter regression expects the eight submitted excerpts in the configured Lab 02 index; static JSON snapshots alone do not initialize that index. Restore the Lab 01 fixtures and index using the earlier reproduction procedure or the submitted excerpt snapshot and matching catalog in a separate test environment.

Run from the repository root. The three synthetic research documents are submitted under `workspace/data/lab02_research/`. To regenerate them in a separate working copy:

```powershell
python scripts/generate_lab02_documents.py
```

The generator writes deterministic synthetic information-retrieval examples, not measured system performance. `retrieval_experiments.md` contains 520 explicitly marked pages (1,536,573 bytes); `evaluation_protocol.md` and `ranking_limitations.md` contain 143 and 155 bytes respectively. `manifest.json` records origins, sizes, page counts and SHA-256 hashes. `control_facts.json` contains the expected facts for evaluation; keep this answer key outside the agent-accessible workspace in future controlled evaluations. The recorded local agent accessed it after reading all five primary passages, which is a potential leakage limitation.

### Exact recorded task requests

**Local research:**

```powershell
python -m harness.run_task start local "Study the three research documents in workspace/data/lab02_research. Find all five CONTROL facts in retrieval_experiments.md using search_document and selective read_range calls. Read the corresponding passages and their surrounding context. Analyze evaluation_protocol.md and ranking_limitations.md. Compare retrieval approaches, limitations and disputed claims. Produce a concise evidence-backed overview with exact source locations, all five verbatim CONTROL facts, document coverage and remaining uncertainties. Use persisted evidence when synthesizing the report. Avoid repeating searches and reads when sufficient evidence has already been collected. Never read the entire large document in one call." --result "Evidence-backed overview with five exact control facts, source references, limitations and coverage" --context 32768
```

**Web research:**

```powershell
python -m harness.run_task start web "Research state-storage approaches for LLM agents. Independently discover relevant public sources using multiple distinct search queries. Prioritize official documentation and research publications. Compare checkpointing, persistent task state, conversation history, external memory, artifact storage and recovery after interruption. Select and fetch at least five independent relevant public sources discovered through search, preferably from different projects or research groups. Save verified evidence immediately after inspecting each source. Use complete exact quotations from fetched content, not search snippets. Reject irrelevant and duplicate sources and record selection decisions. Once five independent verified sources are collected, stop researching and synthesize the final report. Report source URLs, trade-offs, limitations, coverage and remaining uncertainties. Stay within all configured resource budgets." --result "Evidence-backed comparison of state-storage approaches for LLM agents with at least five independent verified public sources" --context 32768
```

The web request supplies a topic and desired result, not a list of URLs. The agent discovers sources itself. Live outputs, IDs and search results may differ across runs.

### Task lifecycle

```powershell
python -m harness.run_task status TASK_ID
python -m harness.run_task resume TASK_ID --worker-stopped
python -m harness.task_cli pause TASK_ID --worker-stopped
python -m harness.task_cli cancel TASK_ID --worker-stopped
```

Replace `TASK_ID` with the printed ID. Stop the old worker before administrative changes or resume. The administrative resume command prepares state; `run_task resume` executes the agent. Cooperative cancellation preserves partial progress and pauses execution; explicit administrative cancellation sets cancelled status. No cross-process worker lease or exactly-once remote side-effect guarantee is provided.

Candidate reports are saved before approval. Inspect the original sources and all claims, then run:

```powershell
python -m harness.review TASK_ID --report traces/reviewed_report.md
python -m harness.review TASK_ID --report traces/reviewed_report.md --approve --reason "Human reviewed evidence and claims"
```

The approval transaction preserves the original candidate and records a separate approved report. Structural checks are not semantic entailment checks.

## Model, context and resource limits

The ITMO `/models` response advertises 262,144 input tokens and 262,144 output tokens separately for `qwen3.8-27b` (see [metadata](traces/final_model_metadata.txt)). The actual combined context window is not independently established. The harness deliberately uses a much smaller working context. UTF-8 byte-based estimates include message overhead and fixed prompt/tool-schema allowances; they are conservative proxies, not exact Qwen tokenizer measurements.

| Limit | Final runs |
|---|---:|
| Working context | 32,768 |
| Output reservation / safety margin | 4,096 / 1,024 |
| Maximum estimated working input | 27,648 |
| Cumulative task tokens | 250,000 |
| Steps / tool calls | 100 / 300 |
| Search requests / HTTP requests | 20 / 60 |
| Per-tool / aggregate step output estimates | 1,500 / 4,000 |
| LLM / tool / HTTP timeout (seconds) | 60 / 30 / 20 |
| Runtime budget (seconds) | 1,800 |
| Retries / initial backoff (seconds) | 2 / 1 |
| Redirect limit / response bytes | 5 / 2,000,000 |

The hook compacts completed message segments while preserving tool-call/result pairing, task goal, constraints, evidence and coverage. Discarded segments are archived; full graph history remains in checkpoints. The model boundary rechecks the estimated input before inference, reserves tokens and reconciles actual provider usage (or conservative estimates if unavailable). Compaction is deterministic and requires no additional model call. Full tool outputs are stored before bounded excerpts and artifact references are returned to the model. The context limit is distinct from the cumulative task budget.

Guardrails reject absolute, traversal and symlink-escape paths; legacy tools use workspace-relative paths while durable research tools use repository-relative paths. Timeouts, retry limits, action counters and budget checks operate in code rather than relying solely on instructions. Search-provider requests and direct HTTP requests are counted separately; retries and redirects consume HTTP allowances. Provider-internal traffic is not observable. The response byte cap is per response, and downloaded bytes count successfully stored bodies rather than failed or partial transfers.

## Durable state and research coverage

Runtime state lives under `artifacts/` (ignored by Git): `tasks.sqlite3` stores task specifications, progress, counters, events and operation records; `graph.sqlite3` stores LangGraph checkpoints keyed by thread ID. Full tool outputs, readable web text, evidence snapshots, archived history and reports are stored as artifacts. Task state includes goal, desired result, constraints, limits, status/reason, plan, decisions, processed document ranges, search history, URL queue, evidence, errors, omissions and artifact references. Local evidence records include document identity, content hash and exact source ranges; web evidence includes URL and verified artifact quotation. Stable operation keys and artifact identities support deduplication. Recovery reconciles unfinished reservations and operations; it does not guarantee atomicity across external systems or arbitrary process termination.

Selective document reads use inclusive 1-based line/page ranges; full-text search returns bounded matches. The 520-page file is not sent whole to the model. The expected control facts are at pages 1, 130, 260, 390 and 520 (lines 6, 2070, 4150, 6230 and 8310).

Web research maintains discovered URLs, selection decisions, fetch status, original/final URL, hashes and artifact references. It deduplicates URLs and source identities, including arXiv variants and identical content hashes. Search snippets are not sufficient evidence. Different documentation pages from one publisher may count separately. The research stops when sufficient verified evidence is collected, rather than claiming exhaustive coverage of the web. The fixed discovery fixture in `tests/test_web_research.py` exercises 55 unique URLs and duplicate discovery, alongside redirect, unavailable, oversized and low-budget cases.

## Final real-model results

| Metric | Unharnessed baseline | Local harness | Web harness |
|---|---:|---:|---:|
| Final status | Incomplete | Completed after review | Completed after review |
| Input tokens | 6,481 | 70,473 | 175,547 |
| Output tokens | 523 | 2,126 | 5,918 |
| Total tokens | 7,004 | 72,599 | 181,465 |
| Model calls | 3 | 15 | 47 |
| Tool calls | 8 | 21 | 55 |
| Automatic compactions | 0 | 4 | 11 |
| Peak actual model input | 4,393 | 6,675 | 4,988 |
| Accounted execution seconds | 5.297 | 24.583 | 174.764 |
| Persisted evidence records | N/A | 11 | 5 |
| Exact CONTROL facts in candidate report | 0/5 (no report) | 5/5 | N/A |

The local and web final runs used one initial request each, with no restart or budget increase. The web run made 10 search requests, 9 direct HTTP requests, 1 redirect and 2 retries; it retained five verified evidence records from distinct sources. Three tool failures were visible and handled. Both runs generated candidate reports autonomously; assistant-assisted corrections were then reviewed and explicitly approved by the user. Original and reviewed reports are both submitted. The approved text must not be attributed entirely to the autonomous agent.

### Baseline interpretation

```powershell
python -m scripts.run_baseline
```

The baseline uses the same local goal, documents, model and conservative working-context stop, with three selective tools but without artifact offloading, MCP, durable evidence, compaction or evidence-only synthesis. It retrieved the five facts but stopped before producing a report when the next estimated input reached 32,040, exceeding the permitted 27,648. This was a configured safety stop, not an observed physical model-context failure. Its lower token count and time reflect early termination, not a successful efficiency advantage. This single-run comparison evaluates the combined harness, not an isolated compaction ablation or unchanged Lab 01 agent. The fact score measures exact report facts, not full semantic accuracy.

## Verification and submission evidence

Run with Elasticsearch available and the Lab 02 index initialized:

```powershell
python -m pytest tests/ -v -s
```

Final regression: **237 passed in 34.65 seconds**, no failures or skips. The 64 guardrail and 67 recovery tests are overlapping subsets, not additional independent tests. MCP indexing, failure handling and path synchronization execute in separate subprocesses to isolate environment configuration and imported modules. Their internal checks passed 18/18, 5/5 and 17/17 respectively. The dependency warning about Pydantic lifespan annotations did not cause test failures.

| Evidence | Files under `traces/` |
|---|---|
| Local real-model run | `final_local_submission_v2.txt`, `final_local_report.md`, `final_local_report_reviewed.md`, `final_local_evidence.json`, `final_local_approved_state.json` |
| Web real-model run | `final_web_submission_v2.txt`, `final_web_report.md`, `final_web_report_reviewed.md`, `final_web_evidence.json`, `final_web_approved_state.json` |
| Completion and review | `final_completion_validation.txt`, `final_review_tests.txt` |
| Baseline | `final_baseline.txt`, `final_baseline_results.json` |
| Guardrails | `final_guardrail_verification.txt` |
| Recovery | `final_recovery_verification.txt` |
| Model metadata | `final_model_metadata.txt` |
| Full regression | `final_regression_tests.txt` |
| Historical local recovery | `recovery/final_local_submission.txt`, `recovery/final_local_synthesis_resume.txt` |

The guardrail trace verifies read/write/move denial for absolute, traversal and symlink paths, valid operations, untrusted document policy enforcement, cooperative cancellation, budgets, timeouts, retries, output limits and HTTP fixtures. The malicious-document test is deterministic code-level verification, not a live-model prompt-injection experiment. Cancellation retained one evidence record and one tool call with paused status.

The recovery trace demonstrates two independent Python processes with the same graph thread ID, restored history, control fact and user constraint. A separate state recovery test restores 1,500 consumed tokens, three steps, two queue entries, one evidence record and one operation record. Artifact replay, operation deduplication, range/evidence persistence and cache behavior are covered by regression tests. The historical local traces show continuation after a synthesis correction; they are development evidence, not an unchanged-version end-to-end restart experiment. The runtime databases and raw artifacts are excluded from Git; retain them locally. Submitted state/evidence exports and reproduction commands document the results but do not constitute a portable checkpoint database.

## Limitations and Lab 03 reuse

- Provider-advertised input/output limits do not establish the combined context window. Conservative estimates may stop a task well below actual model capacity.
- The synthetic local fixture and single baseline run do not establish general retrieval quality or statistical performance. The accessible answer key introduces potential leakage, although all five source passages had already been read.
- Human-assisted report corrections were needed for citation accuracy and claim grounding. Structural checks alone cannot prove semantic correctness.
- Recovery tests establish component-level persistence; historical real-model recovery involved implementation changes. No claim is made of unchanged-version end-to-end crash recovery, concurrent worker safety or exactly-once external effects.
- Web coverage is bounded and time-dependent. PDF binary content is not a general PDF text extraction pipeline; the final web run used a discovered HTML alternative. Download accounting excludes partial/failed bodies.
- Lab 03 can reuse the task contract, SQLite state and graph checkpoint integration, budget/guardrail wrappers, selective document and web research tools, output artifacts, evidence validation and review lifecycle. A scheduler or multi-worker coordination layer is not implemented here.
