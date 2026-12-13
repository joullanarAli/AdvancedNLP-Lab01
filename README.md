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

Run from repository root with the Lab 01 MCP server and Elasticsearch configured.
Use `python -m harness.run_task start local "<goal>" --result "<result>" --context 32768`
or `start web` for topic-only research. `python -m harness.run_task status TASK_ID`
shows durable state. Resume only after the previous worker stops with
`python -m harness.run_task resume TASK_ID --worker-stopped`.
The task management CLI also supports pause and cancel (`python -m harness.task_cli --help`).

The library ReAct agent uses a pre-model hook, model-boundary context recheck,
SQLite task and graph checkpoints, and full output artifacts. The conservative
UTF-8 byte estimate is not an exact Qwen tokenizer. Working context is 32768,
with 4096 output reserve and 1024 estimation margin; default cumulative token
budget is 250000. The advertised endpoint model is qwen3.8-27b; actual combined
context capacity is not independently established. Search and HTTP counters are
separate. The 2 MB download cap is per response, and downloaded_bytes counts
successfully stored bodies, not failed/partial transfers. Recovery does not
promise exactly-once remote effects; stop the old worker before resuming.

Generate synthetic local documents using `python scripts/generate_lab02_documents.py --help`.
Web research uses discovered URLs, exact readable-artifact quotations and
source identity deduplication (arXiv variants, identical content hashes).
Different documentation pages from one publisher may count separately.
Synthesis uses stable evidence IDs and no tools. Structural checks are not
semantic entailment checks. Review the report manually, then run:

```
python -m harness.review TASK_ID --report traces/reviewed_report.md
python -m harness.review TASK_ID --report traces/reviewed_report.md --approve --reason "Human reviewed evidence and claims"
```

The approval transaction preserves the candidate artifact and records a separate
approved report. Never approve a report without checking its claims and omissions.
Lab 03 can reuse task state, budget/guardrail wrappers, artifacts, and checkpoint integration.

Observed development results (not a controlled baseline): local clean run
55577 tokens, 5 compactions, five control facts; web recovered run 221231
accounted tokens, 13 compactions, 11 searches, 5 fetched pages, 7 evidence
records, candidate saved. The web candidate required citation and grounding
corrections. Earlier web run consumed 384511 tokens without a usable report.
Fresh final-version runs and a controlled baseline remain to be verified.
