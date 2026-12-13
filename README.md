# Lab 01 — Conversational File Organizer

A Python conversational file organizer using LangGraph's prebuilt ReAct agent, LangChain, an OpenAI-compatible LLM endpoint, and an Elasticsearch MCP server. The system organizes incoming documents by content, maintains stable document identities, indexes verbatim excerpts, and supports multi-turn search and relocation.

## Results at a glance

The final demonstration on December 12, 2026 used one continuous CLI session with `qwen3.8-27b` and Elasticsearch 8.17.0.

| Metric | Result |
|---|---:|
| Initial / additional documents | 16 / 2 |
| Organized documents / catalog records | 18 / 18 |
| Independently verified SHA-256 hashes | 18/18 |
| Indexed documents / verbatim excerpts | 8 / 8 |
| Independently verified excerpt text and metadata | 8/8 |
| Duplicate document or excerpt IDs | 0 |
| Pending synchronization at end | 0 |
| Classification reasons present | 17/18 |
| Completed conversational turns | 35/37 (94.59%) |
| Distinct tools exercised | 14/14 |
| Standalone MCP regression assertions | 40/40 |
| Trace events | 589 |

## Architecture

```mermaid
flowchart TD
    U[User] --> CLI[CLI and message history]
    CLI --> A[LangGraph prebuilt ReAct agent]
    A --> L[ChatOpenAI / ITMO endpoint]
    A --> M[Managed tool wrappers]
    M --> F[Filesystem and web tools]
    M --> S[On-demand skill tools]
    S --> SK[SKILL.md files]
    M --> C[(Document catalog)]
    M --> MCP[MCP client over stdio]
    MCP --> ES[Elasticsearch MCP server]
    ES --> IDX[(Elasticsearch index)]
    F --> WS[(Workspace)]
    CLI --> T[(JSONL trace)]
    M --> T
```

The agent is constructed with `create_react_agent(llm, all_tools, state_modifier=prompt)`. LangGraph provides the agent/tools cycle and conditional termination; no custom ReAct graph is required. The CLI streams message states using `agent.astream(..., stream_mode='values')`, with `recursion_limit=80`. The model can call tools repeatedly before producing a final answer. There is no unconditional organization enforcement loop: read-only requests remain read-only except for application-managed retries of previously pending synchronization.

Conversation history is retained in memory across turns, including tool calls and results. It is not restored after a restart. Failed turns are logged and completed side effects are retained; inspect state before retrying. The CLI supports single-line input, `/multi` followed by `/end` for multiline requests, and `exit` to terminate. The LLM uses temperature 0.1, a 4096-token output limit, a 60-second timeout and one configured retry.

Managed tools serialize operations with an asynchronous lock. Successful moves update the catalog immediately using temporary-file replacement, then synchronize existing Elasticsearch metadata. Pending synchronization is retried before the next nonempty user turn. Indexing results update catalog indexing status using canonical IDs and per-document counts.

## Repository layout

```text
.
├── agent_app.py
├── tools.py
├── run_mcp_client.py
├── requirements.txt
├── .env.example
├── lab01_setup.ipynb
├── prompts/system_prompt.txt
├── task/task.txt
├── tests/
│   ├── http_test_server.py
│   ├── test_mcp_es.py
│   ├── test_mcp_path_sync.py
│   └── test_mcp_failure.py
├── test_data/
│   ├── initial_input/           # 16 original fixtures
│   ├── additional_files/        # 2 incremental fixtures
│   ├── final_catalog.json
│   ├── elasticsearch_records.json
│   └── elasticsearch_excerpts.json
├── traces/
│   └── demo_session_8a4a72edc64a417bab78843bfdf3ea0e.txt
└── workspace/
    ├── catalog.json
    ├── mcp_es_server.py
    ├── input/                   # empty after demonstration
    ├── data/{courses,instructions,misc,projects}/
    └── skills/
        ├── organize-files/SKILL.md
        └── index-excerpts/SKILL.md
```

The submitted workspace and JSON snapshots represent the final demonstration, not an empty starting state. Empty directories may not be retained by Git.

## Installation

Use Python 3.12 (the tested environment), Elasticsearch 8.x, and access to the configured ITMO endpoint. From the repository root in Windows PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Only copy `.env.example` if `.env` does not already exist. Set the token in the local `.env` file:

```dotenv
ELASTIC_URL=http://localhost:9200
ELASTIC_INDEX=lab01_excerpts
WORKSPACE=./workspace
ITMO_LLM_MODEL=qwen3.8-27b
ITMO_LLM_BASE_URL=http://10.32.2.11:35000/v1
ITMO_LLM_TOKEN=
```

Never commit the actual token or `.env`. Run from the repository root so relative workspace paths resolve correctly. The endpoint may require ITMO network access.

For a new local development Elasticsearch container (only if one does not already exist):

```powershell
docker run -d --name lab01-es -p 127.0.0.1:9200:9200 -e "discovery.type=single-node" -e "xpack.security.enabled=false" -e "ES_JAVA_OPTS=-Xms512m -Xmx512m" docker.elastic.co/elasticsearch/elasticsearch:8.17.0
```

For an existing container, use `docker start lab01-es`. This unauthenticated configuration is for local testing only. Check readiness:

```powershell
Invoke-RestMethod 'http://localhost:9200/_cluster/health?wait_for_status=yellow&timeout=60s'
```

A yellow status can be normal for a single-node cluster with unassigned replicas. The MCP server ensures the configured index exists when needed.

## Reproduce the demonstration

Preserve the submitted artifacts. Use a separate working copy of the repository and a new Elasticsearch index name in its `.env`. In that copy only, archive or remove the contents of `workspace/input/` and `workspace/data/`, and initialize `workspace/catalog.json` to `[]`. Keep the MCP server and skill files. Do not delete the original demonstration index or traces.

Open `lab01_setup.ipynb` in the repository root using the same Python environment. Run the initial setup cells only. The notebook validates 16 initial and two additional UTF-8 `.txt`/`.md` fixtures, each at most 20 KiB, and refuses to initialize a nonempty workspace or index. It does not reset Elasticsearch or overwrite existing documents.

Start the agent in a separate terminal:

```powershell
python agent_app.py
```

Suggested sequence (the exact recorded prompts and responses are in the final trace):

1. Inspect `input/` recursively without moving anything.
2. Organize all initial files by actual content, preserving same-name files and without indexing.
3. Index selected excerpts from six initial documents. Read source and catalog metadata, submit exact spans, and retrieve each by its canonical ID. In the recorded run, two broad indexing prompts failed; staged requests recovered within the same session.
4. Search for BM25 and inverted index; report source paths and line ranges.
5. Re-submit the existing evaluation-metrics excerpt and verify the count remains six.
6. Move indexed `search_notes.md` from courses to misc at the user's request; verify path/category synchronization without re-indexing.
7. While the same CLI waits for input, enable `ADD_NOW` in the notebook's final cell and execute it to introduce the two additional files. Ask the agent to organize only these files, then index and verify their excerpts. The notebook guards against duplicate additions and resets the flag after successful copying.
8. Search for neural networks and collaborative filtering.
9. Exercise missing-file, traversal, destination-collision, write/read and HTTP success/failure scenarios.
10. Stop Elasticsearch, move the indexed neural-networks document to projects, and verify pending synchronization. Restart Elasticsearch and issue an unrelated `ls` request to trigger the automatic retry. Verify the catalog and Elasticsearch independently, then restore the document to courses without re-indexing.
11. Verify final counts using read-only tools, type `exit`, and remove the temporary root-level write-test file.

Document IDs and timestamps are generated at runtime; new runs need not reproduce the exact IDs or model responses in the submitted trace.

## Tool contracts

All filesystem paths are workspace-relative. Do not prefix them with `workspace/`.

| Tool | Purpose |
|---|---|
| `cat` | Read bounded file text |
| `head` | Read first N lines |
| `tail` | Read last N lines |
| `grep` | Find matching lines with bounded results |
| `ls` | List directory entries, optionally recursively |
| `write` | Write or append text with explicit mode |
| `move` | Move documents without overwriting existing destinations |
| `web_fetch` | Fetch HTTP(S) text with bounded output and timeout |
| `list_skills` | Discover skill metadata |
| `load_skill` | Load a named skill on demand |
| `upsert_excerpts` | Validate and insert/update exact excerpts |
| `search_excerpts` | Relevance search or exact document/excerpt ID filtering |
| `count_excerpts` | Count excerpts, optionally by document |
| `update_path` | Synchronize existing excerpt path/category metadata |

The tools use typed argument schemas and structured results. Filesystem protections include absolute-path and parent-traversal rejection, workspace containment checks, symlink escape protection, output bounds, and no-overwrite moves. Moves are restricted to documents in input/data and destinations under data. The agent must not edit the application-managed catalog directly. HTTP errors and timeouts are reported as structured failures. The HTTP tool permits localhost for controlled tests; it is not a general-purpose hardened network sandbox.

## Skills and system prompt

`prompts/system_prompt.txt` defines scope, tool usage, safety, error handling, catalog ownership and exact verification requirements.

- `organize-files`: inspect actual content, classify into courses/instructions/projects/misc, record confidence and reason, preserve collisions with distinct names when authorized, and verify moves. Explicit destination conflicts are rejected rather than silently renamed.
- `index-excerpts`: select up to three useful contiguous spans per target document, preserve exact text and inclusive 1-based line ranges, use canonical IDs, verify retrieval separately from acceptance, and retry rejected records only when appropriate.

Skill metadata is discoverable without loading all instructions. The final trace contains one `list_skills` call and two `load_skill` calls; loaded instructions can be reused from conversation history.

## Catalog and excerpt contracts

The application owns `workspace/catalog.json`. Each record includes `document_id`, `original_path`, `current_path`, `title`, `category`, `content_hash` (SHA-256 of file bytes), `classification_confidence`, `classification_reason`, `indexing_status`, and `note`. Indexing and synchronization errors/status fields are maintained as applicable (`last_indexing_error`, `elasticsearch_sync_status`, `elasticsearch_sync_error`). A move preserves document identity and original path. Empty files are catalogued but must not generate empty excerpts.

The MCP server exposes four tools over stdio and stores records in the configured Elasticsearch index. Each excerpt includes `excerpt_id`, `document_id`, `original_path`, `current_path`, `title`, `category`, `text`, `start_line`, `end_line`, `content_hash`, and `indexed_at`.

The server validates catalog identity, source path, hash and exact nonempty line span. Text is represented by `"\n".join(source_text.splitlines()[start_line-1:end_line])`; do not append an extra newline. The canonical Elasticsearch `_id` and `excerpt_id` are `<document_id>:<start_line>-<end_line>`. Repeated upserts of the same span update the same record. Exact ID retrieval is separate from relevance search. A successful upsert is not by itself retrieval verification.

`update_path` updates existing records without changing their text, IDs or indexing timestamps. The application persists a move before attempting synchronization; if Elasticsearch is unavailable, the catalog records `pending` and an error. On the next nonempty turn it retries pending synchronization before executing the requested agent operation. Successful recovery clears the error.

## Final dataset and indexing results

The initial dataset includes an empty file, ambiguous content, two `weekly.md` files in different source folders, a mislabeled search document and a long lecture (18,873 bytes). All 18 fixtures passed UTF-8, extension and size validation. The two same-named weekly files were preserved as `weekly.md` and `weekly_v2.md`.

| Category | Final documents |
|---|---:|
| courses | 8 |
| instructions | 2 |
| misc | 4 |
| projects | 4 |
| Total | 18 |

| Indexed file | Lines |
|---|---|
| `data/courses/eval_metrics.md` | 1–4 |
| `data/courses/ir_lecture.txt` | 1–3 |
| `data/courses/long_lecture.md` | 1–3 |
| `data/misc/search_notes.md` | 1–4 |
| `data/courses/weekly.md` | 1–3 |
| `data/courses/mislabeled_search.md` | 1–4 |
| `data/courses/neural_networks.md` | 1–6 |
| `data/projects/recommendation_project.txt` | 1–9 |

Index count progressed from zero to six, remained six after repeated indexing and relocation, then increased to eight after incremental indexing. It remained eight through outage recovery and restoration. Ten documents were intentionally not indexed. Independent verification compared all 18 source fixture hashes against organized files and catalog hashes, and all eight Elasticsearch records against catalog metadata, canonical IDs and exact source lines. All integrity assertions passed; one classification reason was missing.

## Testing

Run the standalone MCP tests from the project root with Elasticsearch running:

```powershell
python tests/test_mcp_es.py
python tests/test_mcp_path_sync.py
python tests/test_mcp_failure.py
```

| Test | Passed assertions |
|---|---:|
| Exact excerpt validation, search and idempotency | 18/18 |
| Path synchronization and rejection cases | 17/17 |
| Elasticsearch unavailability | 5/5 |
| Total | 40/40 |

These tests use independent fixtures and temporary index names rather than modifying the demonstration index. Manual filesystem checks also covered read/write/append, bounded output, traversal, symlink escapes, collisions and missing files.

For controlled HTTP tests, start `python tests/http_test_server.py` in another terminal. `/success` returns HTTP 200, `/missing` returns 404, `/large` exercises output truncation, and `/slow` exercises timeout handling. The final conversational trace includes the 200 and 404 cases; large-response and timeout checks were performed separately during development.

## Final trace and reliability

Trace: [`traces/demo_session_8a4a72edc64a417bab78843bfdf3ea0e.txt`](traces/demo_session_8a4a72edc64a417bab78843bfdf3ea0e.txt). Despite the `.txt` extension, it is UTF-8 JSON Lines. Each record includes timestamp, run ID, turn and event. It contains startup, user, graph_transition, tool_call, internal_tool_call, tool_result, catalog_saved, assistant, turn_error and session_end events.

| Event | Count |
|---|---:|
| startup / session_end | 1 / 1 |
| user / assistant | 37 / 35 |
| graph_transition | 222 |
| tool_call / internal_tool_call | 122 / 13 |
| tool_result | 135 |
| catalog_saved | 21 |
| turn_error | 2 |
| Total | 589 |

Session duration: 32 minutes 18 seconds. All 589 records parsed successfully, with one run ID and matching aggregate tool-call/result counts.

| Tool | Calls |
|---|---:|
| cat | 29 |
| count_excerpts | 22 |
| move | 22 |
| search_excerpts | 16 |
| ls | 12 |
| grep | 10 |
| upsert_excerpts | 6 |
| head | 4 |
| tail | 4 |
| update_path | 4 |
| load_skill | 2 |
| web_fetch | 2 |
| list_skills | 1 |
| write | 1 |
| Total | 135 |

Key trace turns: 1–2 inspection and organization; 3–4 generation failures; 5–20 staged indexing and search; 21 idempotency; 22 indexed relocation; 23–28 incremental arrival, organization and indexing; 29–33 error handling and HTTP/write tests; 34–36 outage, automatic retry and restoration; 37 final verification. The retry in turn 35 precedes the requested `ls` call. Independent catalog and Elasticsearch checks confirmed recovery and preservation of the excerpt identity and timestamp.

## Submitted snapshots

- `test_data/final_catalog.json`: final 18 catalog records.
- `test_data/elasticsearch_records.json`: complete final Elasticsearch search response with eight hits.
- `test_data/elasticsearch_excerpts.json`: the eight extracted `_source` records.

These are static evidence, not an automatic Elasticsearch restore mechanism. The live index must be initialized separately for reproduction.

## Limitations

- Turns 3 and 4 returned no final model response. Staged indexing recovered without restarting the CLI. The exact cause is unconfirmed; turn completion was 35/37, not 100%.
- `project_beta.txt` lacks a classification reason; the final catalog intentionally preserves this observed omission (17/18 reasons present).
- The model occasionally misstated category or unindexed counts, reproduced a hash incorrectly (turn 34), and reported stale synchronization status after automatic recovery (turn 35). Independent verification confirmed the final stored data was correct.
- Tool usage is sometimes redundant, particularly when reading catalog metadata. The demonstration is a functional test on a small fixture set, not a statistically representative retrieval or reliability benchmark.
- Conversation history is in memory; this demonstration does not establish crash-atomic transactions across filesystem, catalog and Elasticsearch or comprehensive security against every adversarial input.

## Troubleshooting

If Elasticsearch is unreachable, check the container and `ELASTIC_URL`. Pending path synchronization is retried automatically on the next nonempty turn. If model authentication fails, check the local token, endpoint and network access without printing credentials. If MCP tools fail to load, check the workspace server path and dependencies. For rejected paths, use workspace-relative paths such as `data/courses/weekly.md`. If a model turn fails, inspect the trace and persisted state before issuing a narrower request; completed side effects are not automatically rolled back.

# Lab 02 — Durable agent harness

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
