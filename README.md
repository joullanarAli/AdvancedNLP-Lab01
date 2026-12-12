# Lab 01 — Conversational File Organizer

A Python-based conversational file organizer built with **LangGraph**, **LangChain**, an OpenAI-compatible LLM endpoint, and an **MCP server backed by Elasticsearch**.

The agent organizes documents from an `input/` area into topic-based folders under `data/`, maintains a document catalog, and indexes selected verbatim excerpts in Elasticsearch. The CLI preserves conversation history across turns, allowing the user to organize newly added files and search previously indexed material in the same session.

## Features

- Conversational CLI with multi-turn message history.
- LangGraph prebuilt ReAct agent with tool calling.
- Eight filesystem/web tools: `cat`, `head`, `tail`, `grep`, `ls`, `write`, `move`, and `web_fetch`.
- Workspace-relative path validation and protection against paths escaping the workspace.
- No-overwrite move behavior and structured tool errors.
- Two on-demand skills:
  - `organize-files` — document classification and safe organization.
  - `index-excerpts` — excerpt selection, metadata creation, indexing, and verification.
- Application-managed `catalog.json` with stable document IDs and content hashes.
- MCP tools for Elasticsearch excerpt upsert, search, count, and path metadata updates.
- Stable excerpt IDs so re-indexing updates existing records instead of creating duplicates.
- Trace files recording CLI conversations and tool activity.

## Architecture

```mermaid
flowchart TD
    U[User] --> CLI[Interactive CLI<br/>agent_app.py]
    CLI --> A[LangGraph ReAct agent]
    A --> L[ChatOpenAI<br/>ITMO OpenAI-compatible endpoint]
    A --> FT[Filesystem and web tools]
    A --> ST[Skill tools]
    ST --> SK[SKILL.md files]
    A --> MCP[MCP client]
    MCP --> ES[Elasticsearch MCP server<br/>workspace/mcp_es_server.py]
    ES --> IDX[(Elasticsearch index)]
    CLI --> CAT[Application catalog synchronization]
    CAT --> C[(workspace/catalog.json)]
    CLI --> TRACE[(traces/)]
    FT --> WS[(workspace/)]
```

### LangGraph execution graph

The application constructs its agent using LangGraph's prebuilt `create_react_agent` function:

```python
agent = create_react_agent(llm, all_tools, state_modifier=PROMPT)
```

The prebuilt ReAct agent manages the execution graph. It uses two main nodes:

- **Agent node:** invokes the LLM with the conversation history, system instructions, and available tool descriptions. The model decides whether to request a tool or return a final answer.
- **Tools node:** executes the requested tool calls and returns their results to the agent.

The graph uses conditional routing after the agent node. If the model requests a tool, execution proceeds to the tools node. After the tool finishes, control returns to the agent. If the model produces a final response without requesting another tool, execution terminates.

```mermaid
flowchart TD
    START --> AGENT[Agent node: LLM]
    AGENT -->|Tool call requested| TOOLS[Tools node]
    TOOLS -->|Tool results| AGENT
    AGENT -->|Final response| END
```

This is the execution graph provided by the prebuilt ReAct agent, not a separately implemented custom graph.

### Conversation history

The CLI maintains a `history` list containing LangChain message objects. Each user message is appended as a `HumanMessage`, and the complete message state returned by `agent.ainvoke()` replaces the previous history.

Consequently, conversation history includes user messages, assistant responses, tool calls, and tool results. It is preserved across multiple turns within the same running CLI session. History is stored in memory and is not restored after restarting the application.

### Execution limits and termination

Agent invocations use LangGraph's `recursion_limit` configuration to limit graph execution:

- Main user-turn invocation: `recursion_limit=80`.
- Additional enforcement invocation: `recursion_limit=40`.

If the graph exceeds its configured recursion limit, LangGraph raises an exception. The main CLI invocation catches agent exceptions, reports the error, and removes the failed user message from the conversation history. Exceptions raised during an additional enforcement invocation are not handled by a separate local exception handler.

The application also implements a separate enforcement loop with a maximum of four additional passes. If files remain in `input/` after the initial agent response, the application asks the agent to inspect and organize the remaining files. This enforcement loop is separate from LangGraph's recursion limit.

The CLI terminates when the user enters `exit` or `quit`, or when the input stream ends (EOF or keyboard interruption).

### ReAct execution

The ReAct cycle is managed by LangGraph's prebuilt agent. The CLI submits the current conversation state, and LangGraph repeatedly executes the agent and tools nodes until the model produces a final response.

The trace files provide execution evidence through `[tool_call]`, `[tool_result]`, and `[agent text]` entries.

## Repository layout

```text
Task1v2/
├── agent_app.py
├── tools.py
├── run_mcp_client.py
├── requirements.txt
├── .env                    # local configuration; do not commit
├── prompts/
│   └── system_prompt.txt
├── task/
│   └── task.txt
├── test_data/
│   ├── initial_input/      # 16 original test documents
│   └── additional_files/   # 2 additional test documents
├── traces/
│   ├── demo_session_20261122_015055.txt
│   ├── demo_session_20261122_030306.txt
│   └── demo_session_20261122_031140.txt
└── workspace/
    ├── catalog.json
    ├── mcp_es_server.py
    ├── input/              # incoming documents; empty after the demo
    ├── data/
    │   ├── courses/
    │   ├── instructions/
    │   ├── misc/
    │   └── projects/
    └── skills/
        ├── organize-files/
        │   └── SKILL.md
        └── index-excerpts/
            └── SKILL.md
```

The active workspace is configured through `WORKSPACE` in `.env`. Paths passed to filesystem tools are relative to the workspace; do not prefix them with `workspace/`.

## Requirements

- Python 3.10 or newer (the tested environment used Python 3.12).
- A running Elasticsearch 8.x instance reachable at the configured `ELASTIC_URL`.
- Access to the ITMO OpenAI-compatible model endpoint and a valid API token.

Python package versions are pinned in [`requirements.txt`](requirements.txt) to the versions installed in the tested virtual environment.

## Installation and configuration

### 1. Create and activate a virtual environment

Windows PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 2. Configure environment variables

Create a local `.env` file in the project root:

```env
ITMO_LLM_TOKEN=YOUR_TOKEN_HERE
ELASTIC_URL=http://localhost:9200
ELASTIC_INDEX=lab01_excerpts
WORKSPACE=./workspace
```

Replace `YOUR_TOKEN_HERE` with your own token. Do not commit `.env` or include the token in traces, screenshots, or submitted documentation.

The model configuration used by the application is:

- Model: `qwen3.8-27b`
- API base URL: `http://10.32.2.11:35000/v1`
- API key: read from `ITMO_LLM_TOKEN`

The application uses `ChatOpenAI` through `langchain-openai` to communicate with the OpenAI-compatible endpoint.

### 3. Start Elasticsearch

Start your local Elasticsearch 8.x service and make sure it is reachable at the `ELASTIC_URL` configured above. For the default configuration, check:

```powershell
Invoke-RestMethod http://localhost:9200
```

The MCP server ensures that the configured index and its mapping exist when the server starts. A separate index-creation script is not required.

### 4. Run the application

From the project root, with the virtual environment activated:

```powershell
python agent_app.py
```

The application starts the MCP server connection as part of its configured MCP client setup. Use the interactive prompt to send requests. Enter `exit` to leave the CLI.

## Reproducing the initial document-organization demo

The repository keeps the original test documents under `test_data/initial_input/`. To restore them into an empty workspace input directory for a fresh demonstration, run this from the project root:

```powershell
New-Item -ItemType Directory -Force .\workspace\input | Out-Null
Copy-Item .\test_data\initial_input\* .\workspace\input\ -Recurse -Force
```

Then start the application:

```powershell
python agent_app.py
```

Example first request:

> Look at input. What documents are there? Organize them by topic in data.

The test set contains 16 UTF-8 text/Markdown files, including:

- Several subject areas (courses, instructions, projects, and miscellaneous notes).
- An empty file.
- An ambiguous document.
- Two files named `weekly.md` in different source subfolders.
- A document whose content indicates a different category from its original folder.

The agent should classify documents based on their content and context, move them into the appropriate `data/` category, and preserve the two same-named files without overwriting either one.

## Incremental files

Two additional documents are preserved separately in `test_data/additional_files/`:

- `neural_networks.md`
- `recommendation_project.txt`

They were introduced after the initial organization. To reproduce the incremental-arrival scenario, copy them into `workspace/input/` while the CLI is running:

```powershell
Copy-Item .\test_data\additional_files\* .\workspace\input\ -Force
```

Then ask the running agent:

> I added two files. Inspect and organize only the new ones.

The first incremental demonstration moved:

- `neural_networks.md` into `data/courses/`.
- `recommendation_project.txt` into `data/projects/`.

Only the newly added files were processed; the existing organized documents were left in place.

### Handling files with existing destination names

A later test introduced copies of the same two additional files again, while documents with those names already existed in `data/`.

The move tool did not overwrite the existing documents. Instead, the new files were organized under distinct names:

```text
data/courses/neural_networks_v2.md
data/projects/recommendation_project_v2.txt
```

These new catalog records have distinct document IDs from the earlier documents, even though their content hashes match the corresponding original copies. This demonstrates that separate incoming files can be preserved without overwriting existing destination files.

## Skills

Only skill metadata is exposed to the agent initially. The full skill instructions are loaded on demand.

### `organize-files`

Located at `workspace/skills/organize-files/SKILL.md`. It guides the agent through:

- Inspecting incoming documents.
- Classifying them by topic and content.
- Calling the move tool with a classification confidence and reason.
- Preserving document identity.
- Leaving catalog modifications to the application.

### `index-excerpts`

Located at `workspace/skills/index-excerpts/SKILL.md`. It guides the agent through:

- Reading source documents and catalog metadata.
- Selecting useful, exact excerpts.
- Recording inclusive, 1-based line ranges.
- Creating stable excerpt IDs.
- Upserting records through MCP.
- Checking indexing results and verifying retrieval separately.

## Document catalog

The application maintains `workspace/catalog.json`. The catalog is application-managed: the agent may read it, but must not write or modify it directly.

Each document record includes:

| Field | Meaning |
|---|---|
| `document_id` | Stable identifier for the document |
| `original_path` | Original workspace-relative source path |
| `current_path` | Current workspace-relative location |
| `title` | Document title or derived filename title |
| `category` | Current organizational category |
| `content_hash` | Hash of the document content |
| `classification_confidence` | Classification confidence (`high`, `medium`, or `low`) |
| `classification_reason` | Short explanation for the classification |
| `indexing_status` | Indexing state maintained by the application |

A document keeps its `document_id` when moved. The move operation returns the identity and content hash; application-side post-processing updates the catalog after successful moves. The application also synchronizes path/category metadata for indexed excerpts through the MCP `update_path` tool.

The empty test document remains represented in the catalog; it should not produce an empty excerpt.

## Elasticsearch and excerpt contract

The MCP server is implemented in `workspace/mcp_es_server.py`. It exposes tools for:

- `upsert_excerpts` — insert or update excerpt records.
- `search_excerpts` — retrieve relevant excerpts.
- `count_excerpts` — count indexed records.
- `update_path` — update path/category metadata for all excerpts belonging to a document.

The configured index name is `lab01_excerpts`.

An excerpt record contains:

| Field | Meaning |
|---|---|
| `excerpt_id` | Stable identifier for the source document excerpt |
| `document_id` | ID of the source document in the catalog |
| `current_path` | Current workspace-relative source path |
| `original_path` | Original workspace-relative source path |
| `title` | Source document title |
| `category` | Source document category |
| `text` | Verbatim excerpt text |
| `start_line` | Inclusive, 1-based first line |
| `end_line` | Inclusive, 1-based last line |
| `content_hash` | Source document content hash |
| `indexed_at` | Timestamp assigned by the MCP server |

The excerpt ID is used as the Elasticsearch document ID. Re-indexing the same excerpt therefore updates the existing record rather than creating a duplicate. Moving a document updates its path/category metadata without requiring the excerpt text to be indexed again.

**Indexing and retrieval verification are distinct:** a successful upsert confirms that Elasticsearch accepted a record; a subsequent search that returns the expected excerpt ID and source metadata verifies that the record is retrievable.

## Demonstrated indexing workflow

Example request for the initially organized documents:

> Select useful excerpts about search and save them with metadata in Elastic.

The initial indexing demonstration selected excerpts from six documents, submitted them through the MCP upsert tool, and reported zero rejected records.

A subsequent incremental indexing request indexed excerpts from the two additional documents only:

> Index useful excerpts from the newly added documents only. Do not re-index existing documents. Verify the indexed records and report successful indexing separately from retrieval verification.

The incremental upsert added two records, bringing the index count from six to eight. The two new records were separately retrieved and checked against their expected excerpt IDs, document IDs, and paths.

### Indexing the later `_v2` documents

The two subsequently added `_v2` documents were indexed with two excerpts each, adding four records to Elasticsearch.

The final expected index count after these operations is **12 excerpt records**:

| Indexing operation | Records added | Total records |
|---|---:|---:|
| Initial indexing | 6 | 6 |
| First incremental indexing | 2 | 8 |
| Indexing the two `_v2` documents | 4 | 12 |
| Re-indexing two existing excerpts | 0 new records | 12 |

### Repeated indexing and idempotency

Two previously indexed excerpts were submitted again using their existing excerpt IDs:

- `neural_networks.md:1-6`
- `recommendation_project.txt:1-9`

The upsert operation completed without rejected records. The total Elasticsearch count remained 12 before and after the operation.

This demonstrates idempotent indexing: submitting an existing excerpt with the same stable ID updates its record rather than creating a duplicate.

To search indexed material, ask a natural-language question about the indexed excerpts. The agent can use `search_excerpts` and then open the corresponding source document using the filesystem tools.

## Navigational search and source verification

A separate test asked the agent to search Elasticsearch for `neural networks` and inspect the corresponding source.

The agent:

1. Searched Elasticsearch for relevant excerpts.
2. Identified `nn-v2-001` as a relevant result.
3. Opened `data/courses/neural_networks_v2.md` using the `cat` tool.
4. Compared the indexed excerpt with the original source text and line range.
5. Reported the excerpt ID, document ID, source path, and line range.

This verifies that search results can be traced back to their source documents and that the indexed excerpt text corresponds to the source.

## Moving an already indexed document

A move preserves the document ID and content hash. After the move, application-side synchronization updates the catalog and Elasticsearch path/category metadata. The Elasticsearch record count should remain unchanged because a move is a metadata update, not a new excerpt insertion.

The demonstration moved `neural_networks.md` from `data/courses/` to `data/projects/` and then back to `data/courses/`.

Both moves preserved the document ID and content hash. The final catalog and Elasticsearch metadata were independently checked and confirmed to contain:

```text
data/courses/neural_networks.md
```

Allow the application to finish the turn before checking the catalog or Elasticsearch. Catalog and Elasticsearch synchronization is performed by application post-processing after the agent turn; an agent-side inspection during that same turn may observe the previous path before post-processing completes.

## Error handling and tool tests

The latest demonstration session tested error handling and web fetching.

| Test | Expected behavior | Observed result |
|---|---|---|
| `cat` on a nonexistent file | Return a structured error | Returned `not a file` error |
| Move to an existing destination | Refuse to overwrite | Returned destination conflict |
| List source and destination folders after failed move | Confirm files remain intact | Both original files were present |
| `web_fetch` on `https://example.com/` | Fetch successfully | HTTP 200; page title `Example Domain` |
| `web_fetch` on an invalid domain | Return a fetch error without retrying | DNS resolution error returned |
| Catalog after failed operations | Remain unchanged | No successful moves; catalog unchanged |

The exact error returned by the invalid-domain fetch test was:

```text
[Errno 11001] getaddrinfo failed
```

The failed operations did not create, modify, or move files and did not index anything.

## Trace and demonstration state

The trace directory stores timestamped interactive sessions. The submitted demonstration traces cover the following scenarios:

| Trace file | Main scenarios |
|---|---|
| `demo_session_20261122_015055.txt` | Initial organization of 16 documents, classification, file moves, initial indexing, incremental file arrival, and search |
| `demo_session_20261122_030306.txt` | Repeated indexing and verification that stable excerpt IDs prevent duplicate records |
| `demo_session_20261122_031140.txt` | Browsing, moving documents between categories, adding new files with existing destination names, incremental indexing, repeated indexing, source navigation, error handling, and web-fetch success/failure |

The final demonstrated workspace contains **20 organized documents**:

| Category | Documents |
|---|---:|
| `courses` | 10 |
| `instructions` | 2 |
| `projects` | 5 |
| `misc` | 3 |
| **Total** | **20** |

The expected Elasticsearch index contains **12 excerpt records** after the initial, incremental, and `_v2` indexing operations. Re-indexing two existing excerpts did not increase this count.

The latest session began with an empty `input/` directory because the original documents had already been organized during the earlier session. The later session then tested browsing, moves, and the arrival of new copies of the additional documents.

The traces are demonstration artifacts, not a substitute for running the application. Re-run the workflow against a clean input directory and a suitable Elasticsearch index when reproducing the experiment.

## Safety and operational notes

- Filesystem tool paths are workspace-relative.
- Path resolution checks that a target remains inside the configured workspace.
- The move tool does not overwrite an existing destination.
- The application manages `catalog.json`; the agent must not edit it directly.
- Tool errors are returned as structured results so the agent can explain failures.
- Keep API tokens in `.env`; never place secrets in source code or version control.
- Do not delete or reset the workspace or Elasticsearch index if you need to preserve the demonstrated final state.

## Troubleshooting

**Elasticsearch connection error**

- Confirm the Elasticsearch service is running.
- Check `ELASTIC_URL` in `.env`.
- Confirm that the URL is reachable from the machine running the application.

**LLM authentication or connection error**

- Confirm that `ITMO_LLM_TOKEN` is set in `.env`.
- Check the configured endpoint and model access.
- Do not paste the token into source files or trace logs.

**MCP tools are unavailable**

- Confirm that `workspace/mcp_es_server.py` exists.
- Check the MCP server configuration in `agent_app.py`.
- Review the CLI trace and terminal output for server startup errors.

**A path is rejected**

- Pass a path relative to the workspace, such as `input/notes.md` or `data/courses/notes.md`.
- Do not prefix paths with `workspace/`.
- Do not use paths that resolve outside the workspace.

## License and academic use

This repository was prepared as an ITMO Advanced NLP laboratory assignment. Add the license and attribution terms required by the course or by any included third-party material before public redistribution.