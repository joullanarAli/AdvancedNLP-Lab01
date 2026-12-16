# Lab 04 — Automated Corpus Ingestion and Scheduled Topic Analysis with Temporal

## 1. Overview

This project extends the conversational file organizer, durable agent harness, and hierarchical retrieval system developed in Labs 01–03 with automatic document ingestion and scheduled corpus-wide topic analysis using Temporal.

The system implements two independent automated workflows:

- **IngestionWorkflow:** automatically detects, organizes, catalogs, and indexes newly added documents.
- **TopicWorkflow:** periodically analyzes the indexed corpus and publishes a grounded Markdown report containing discovered topics, supporting evidence, and explicit coverage information.

Both workflows reuse the existing LLM-based agents, MCP tools, Elasticsearch indexes, and persistent execution harness.

The system supports bounded retries, duplicate protection, durable progress, worker interruption and recovery, and idempotent report publication.

## 2. Objectives

The main objectives of Lab 04 are:

- Automatically process completed document arrivals without manual CLI interaction.
- Preserve document identity and source provenance throughout ingestion.
- Maintain consistency between the filesystem, document catalog, and Elasticsearch.
- Execute periodic topic analysis through a real Temporal Schedule.
- Freeze the analysis scope at the beginning of each report.
- Produce evidence-grounded reports with explicit coverage and omissions.
- Recover interrupted execution without resetting accumulated resource usage.
- Prevent duplicate ingestion and duplicate report publication.
- Preserve previous reports and maintain a latest-report pointer.

## 3. Architecture

```text
                    New documents
                          |
                          v
                  workspace/input/
                          |
                          v
                  File Detector
                          |
                          v
                   Temporal Server
                          |
             +------------+------------+
             |                         |
             v                         v
      IngestionWorkflow           TopicWorkflow
             |                         |
             v                         v
       ingest_file              analyze_topics
             |                         |
             v                         v
      Lab 01/03 Agent          Durable Topic Agent
             |                         |
             +------------+------------+
                          |
                          v
                 Lab 02 Agent Harness
                          |
             +------------+------------+
             |            |            |
             v            v            v
          L0 Catalog   L1 Index     L2 Index
             |                         |
             |                         v
             |                  Grounded Evidence
             |                         |
             |                         v
             |                  publish_topics
             |                         |
             +-------------------------+
                          |
                          v
               Markdown Topic Reports
```

Temporal is responsible for workflow orchestration, activity scheduling, retry policies, and durable workflow execution.

Filesystem operations, Elasticsearch access, embedding generation, LLM calls, and report publication are performed inside Activities rather than workflow definitions.

Large documents, agent state, and intermediate analysis results are maintained outside Temporal workflow history.

## 4. Reuse of Previous Laboratories

| Laboratory | Reused functionality |
|---|---|
| Lab 01 | File organization, filesystem tools, document catalog, MCP integration |
| Lab 02 | Durable execution harness, resource budgets, persistent task state, grounding, context management |
| Lab 03 | Hierarchical retrieval, semantic embeddings, L0/L1/L2 indexing, source verification |
| Lab 04 | Automatic ingestion, Temporal workflows, scheduled topic analysis, recovery, report publication |

The previous laboratory documentation is preserved in:

- `README_LAB02.md`
- `README_LAB03.md`

Lab 04 does not replace the existing agent architecture with a new independent ReAct implementation.

## 5. Repository Structure

```text
.
├── agent_app.py
├── tools.py
├── corpus_automation/
│   ├── __init__.py
│   ├── activities.py
│   ├── config.py
│   ├── detector.py
│   ├── identity.py
│   ├── ingestion.py
│   ├── lock.py
│   ├── move_journal.py
│   ├── report_io.py
│   ├── schedules.py
│   ├── topics.py
│   ├── worker.py
│   └── workflows.py
├── harness/
│   ├── ingest.py
│   ├── budget.py
│   ├── state_store.py
│   ├── task.py
│   └── ...
├── hierarchical_retrieval/
│   ├── audit.py
│   ├── corpus.py
│   ├── indexer.py
│   ├── retrieval.py
│   ├── schema.py
│   └── ...
├── workspace/
│   ├── input/
│   ├── data/
│   │   └── _reports/
│   ├── catalog.json
│   ├── topic_reports.json
│   ├── mcp_es_server.py
│   └── skills/
├── test_data/
│   ├── lab04/
│   │   ├── initial_arrivals/
│   │   ├── corpus_growth/
│   │   ├── final_demo/
│   │   └── final_ingestion/
│   └── lab04_manifest.json
├── tests/
├── traces/
│   └── lab04_submission_trace.txt
├── requirements.txt
├── .env.example
├── README_LAB02.md
├── README_LAB03.md
└── README.md
```

Runtime SQLite databases and intermediate artifacts are stored locally under `artifacts/` and are not committed.

## 6. Implementation Components

| Module | Responsibility |
|---|---|
| `detector.py` | Detect stable document arrivals and submit ingestion workflows |
| `identity.py` | Generate deterministic ingestion identities |
| `workflows.py` | Define Temporal workflows and activity execution policies |
| `activities.py` | Execute ingestion, topic analysis, and report publication |
| `ingestion.py` | Connect Temporal ingestion with persistent harness tasks |
| `harness/ingest.py` | Guarded ingestion agent with frozen scope and durable progress |
| `move_journal.py` | Recover interrupted document moves |
| `topics.py` | Corpus-wide topic analysis and publication |
| `report_io.py` | Report rendering and persistence support |
| `lock.py` | Coordinate corpus-writing operations |
| `worker.py` | Register workflows and Activities with Temporal |
| `schedules.py` | Create, inspect, pause, resume, and delete Temporal Schedules |
| `config.py` | Load Temporal connection configuration |
| `indexer.py` | Validate and index hierarchical document records |
| `audit.py` | Verify corpus consistency and generate a manifest |

## 7. Hierarchical Storage Model

The project retains the hierarchical storage model introduced in Lab 03.

### L0 — Document Catalog

Stored in:

```text
workspace/catalog.json
```

The catalog maintains document identity, original path, current path, category, content hash, and indexing metadata.

Legacy excerpt indexing and hierarchical indexing are represented separately:

- `indexing_status`: legacy excerpt indexing state.
- `hierarchical_indexing_status`: verified L1/L2 indexing state.

The hierarchical status is updated only after successful Elasticsearch indexing and count verification.

Catalog updates use atomic file replacement to reduce the risk of partially written JSON files.

### L1 — Document-Level Index

Elasticsearch index:

```text
lab03_l1
```

Contains document-level information, including identity, path, title, description, summary, structure, and semantic embedding.

### L2 — Fragment-Level Index

Elasticsearch index:

```text
lab03_l2
```

Contains source fragments, document references, fragment identities, exact text, line ranges, and semantic embeddings.

The indexing implementation validates source coverage and fragment text against the original document.

### Semantic Embeddings

The existing Lab 03 embedding configuration is reused:

- Model: `sentence-transformers/all-MiniLM-L6-v2`
- Embedding dimension: 384
- Execution: CPU

## 8. Task 1 — Automatic Document Ingestion

### 8.1 File Detection

The detector periodically scans `workspace/input/` for supported documents.

Supported formats:

- `.md`
- `.txt`

The detector checks file size and modification time across consecutive scans before submitting a document.

Temporary files with unsupported extensions are ignored. Producers can therefore write a temporary file and rename it to its final extension after writing is complete.

The stability check is a practical heuristic rather than a guarantee that an arbitrary external writer has finished. Atomic rename is the recommended arrival protocol.

### 8.2 Workflow Identity

An ingestion workflow identity is derived deterministically from the document's input path and content hash.

Repeated submission of the same identity uses Temporal's duplicate-rejection policy.

This prevents repeated detector events from creating multiple workflow executions for the same document arrival.

### 8.3 Ingestion Execution

The ingestion workflow executes the existing guarded ingestion agent through an Activity.

The agent:

1. Validates the input document and its content hash.
2. Freezes the document scope.
3. Inspects the document.
4. Determines an appropriate category.
5. Moves the document into the organized data directory.
6. Registers or reconciles its L0 identity.
7. Generates and indexes L1 and L2 records.
8. Verifies successful indexing.
9. Records durable completion.

The ingestion agent uses the existing filesystem tools and MCP integration.

### 8.4 Recovery and Idempotency

Recovery is supported by:

- Deterministic workflow identities.
- Persistent harness task identities.
- Durable progress records.
- Move-intent reconciliation.
- Stable document identities.
- Deterministic Elasticsearch record identities.
- Verification before completion.

If a document has already been moved successfully, a retry can reconcile its catalog entry and continue indexing rather than moving the document again.

The detector rescans the input directory when restarted.

Document replacement and deletion synchronization are outside the scope of this laboratory.

## 9. Task 2 — Scheduled Corpus Topic Analysis

### 9.1 Temporal Schedule

Topic analysis is triggered by a real Temporal Schedule.

The schedule supports configurable execution intervals and token budgets.

The overlap policy is `SKIP`, preventing overlapping executions of the same schedule.

The demonstration used:

- Schedule ID: `lab04-final-topics`
- Interval: 300 seconds
- Token budget: 600,000 tokens per analysis

### 9.2 Frozen Corpus Scope

At the beginning of a topic-analysis task, the source-document scope is frozen.

Generated reports are excluded from the source corpus.

Documents added after the scope is frozen are considered in a subsequent report rather than silently changing the current report's scope.

### 9.3 Topic Discovery and Grounding

The topic-analysis agent examines document-level information and uses L2 fragments as supporting evidence.

Topics are associated with descriptions and verified source references.

Evidence includes:

- Document identity.
- Document path.
- Fragment identity.
- Source line range.
- Verbatim supporting quotation.

The analysis processes documents incrementally and persists completed progress.

The report distinguishes successfully analyzed documents from unread or failed documents.

### 9.4 Report Publication

Reports are generated as Markdown files under:

```text
workspace/data/_reports/
```

Each report contains:

- Analysis period.
- Frozen corpus scope.
- Coverage information.
- Report status.
- Discovered topics and descriptions.
- Supporting document references.
- L2 evidence and source links.
- Explicit omissions and errors.

Reports are registered in L0 and indexed through the hierarchical retrieval system.

Report history and the latest-report pointer are maintained in:

```text
workspace/topic_reports.json
```

A stable report identity is derived from the corresponding analysis execution.

Repeated publication of the same report identity does not create another report or another catalog entry.

Previously published reports remain available.

## 10. Temporal Workflows and Activities

### Workflows

| Workflow | Purpose |
|---|---|
| `IngestionWorkflow` | Automatically organize and index one document arrival |
| `TopicWorkflow` | Analyze a frozen corpus and publish its report |

### Activities

| Activity | Purpose |
|---|---|
| `ingest_file` | Execute the guarded ingestion agent |
| `analyze_topics` | Discover topics and persist grounded analysis |
| `publish_topics` | Publish and register the completed report |

The topic workflow separates analysis from publication so that publication can be retried independently.

### Retry and Timeout Configuration

| Activity | Start-to-close timeout | Schedule-to-close timeout | Maximum attempts |
|---|---:|---:|---:|
| `ingest_file` | 70 minutes | 4 hours | 3 |
| `analyze_topics` | 70 minutes | 4 hours | 3 |
| `publish_topics` | 10 minutes | 35 minutes | 3 |

Ingestion and topic analysis emit periodic Activity heartbeats.

The configured heartbeat timeouts are:

- Ingestion: 45 seconds.
- Topic analysis: 90 seconds.

The worker processes at most one Activity concurrently. Corpus-writing operations are additionally coordinated through a shared writer lock.

Incomplete ingestion results are not silently reported as successful completion.

## 11. Durable Agent Harness

The Lab 02 harness provides persistent execution state and resource accounting.

The automated workflows retain:

- Harness task identity.
- Task status.
- Frozen document scope.
- Completed work.
- Model-call counters.
- Tool-call counters.
- Token consumption.
- Failed-call information.
- Intermediate artifacts.

A Temporal Activity retry reconnects to the corresponding persistent harness task.

Previously completed work is retained, and accumulated resource usage is not reset when a worker restarts.

The default ingestion token budget is 100,000 tokens. The demonstrated topic-analysis budget is 600,000 tokens.

The existing harness also provides context management, resource limits, grounding, and output controls.

## 12. Installation

### Requirements

- Python 3.12.
- Docker.
- Elasticsearch 8.17.
- Temporal CLI.
- Access to an OpenAI-compatible LLM endpoint.
- Access to the configured embedding model.

The implementation was demonstrated on Windows using PowerShell.

### Create the Python Environment

```powershell
python -m venv .venv

.\.venv\Scripts\Activate.ps1

python -m pip install -r requirements.txt
```

Verify dependencies:

```powershell
python -m pip check
```

### Main Dependency Versions

| Dependency | Version |
|---|---|
| LangGraph | 0.6.11 |
| LangChain | 0.3.27 |
| LangChain MCP Adapters | 0.1.11 |
| MCP | 1.12.4 |
| Elasticsearch Python Client | 8.17.0 |
| Sentence Transformers | 3.4.1 |
| Transformers | 4.57.6 |
| PyTorch | 2.15.0 |
| Temporal Python SDK | 1.38.0 |
| Protobuf | 7.37.0 |
| Nexus RPC | 1.6.0 |
| Pytest | 8.4.2 |

The complete pinned dependency list is available in `requirements.txt`.

## 13. Environment Configuration

Create a local environment file:

```powershell
Copy-Item .env.example .env
```

Configure the LLM endpoint and credentials in `.env`.

Example configuration:

```dotenv
WORKSPACE=./workspace
ELASTIC_URL=http://localhost:9200
ELASTIC_INDEX=lab02_excerpts

ITMO_LLM_MODEL=qwen3.8-27b

TEMPORAL_ADDRESS=127.0.0.1:7233
TEMPORAL_NAMESPACE=default
TEMPORAL_TASK_QUEUE=lab04
```

The LLM base URL and authentication variables must match the configured provider.

Do not commit `.env` or authentication credentials.

Run all project commands from the repository root.

## 14. Starting the Infrastructure

### Elasticsearch

For a new local Elasticsearch installation:

```powershell
docker run -d --name lab01-es `
    -p 9200:9200 `
    -e "discovery.type=single-node" `
    -e "xpack.security.enabled=false" `
    -e "ES_JAVA_OPTS=-Xms1g -Xmx1g" `
    docker.elastic.co/elasticsearch/elasticsearch:8.17.0
```

If the existing container is already available:

```powershell
docker start lab01-es
```

Verify the connection:

```powershell
Invoke-RestMethod http://localhost:9200
```

The disabled-security configuration is intended for local development only.

### Temporal Server

Install the Temporal CLI using the official installation instructions:

https://docs.temporal.io/cli

Start a persistent local development server in a separate terminal:

```powershell
New-Item -ItemType Directory -Force `
    "$env:USERPROFILE\tools\temporal" | Out-Null

temporal server start-dev `
    --db-filename "$env:USERPROFILE\tools\temporal\temporal.db"
```

Default endpoints:

- Temporal service: `127.0.0.1:7233`
- Temporal Web UI: `http://localhost:8233`

Verify the service:

```powershell
temporal operator cluster health
```

The demonstration used Temporal CLI 1.10.2 and Temporal Server 1.32.3.

## 15. Starting the Worker and Detector

### Terminal 1 — Temporal Server

Keep the Temporal development server running.

### Terminal 2 — Worker

Activate the Python environment and run:

```powershell
python -u -m corpus_automation.worker
```

Expected startup message:

```text
WORKER READY: 127.0.0.1:7233 default lab04
```

### Terminal 3 — Detector

```powershell
python -u -m corpus_automation.detector
```

The detector continuously monitors the input directory.

### Terminal 4 — Controller

Use this terminal for document arrivals, schedule management, and verification.

To capture native Python output reliably in PowerShell, use:

```powershell
python -u -m corpus_automation.worker 2>&1 |
    Tee-Object -FilePath $env:TEMP/lab04_worker_demo.txt
```

The same logging approach can be used for the detector.

## 16. Schedule Management

Create a schedule:

```powershell
python -m corpus_automation.schedules create `
    --id lab04-demo `
    --seconds 300 `
    --tokens 600000
```

Inspect the schedule:

```powershell
python -m corpus_automation.schedules status `
    --id lab04-demo
```

Pause the schedule:

```powershell
python -m corpus_automation.schedules pause `
    --id lab04-demo
```

Resume the schedule:

```powershell
python -m corpus_automation.schedules resume `
    --id lab04-demo
```

Delete the schedule when it is no longer needed:

```powershell
python -m corpus_automation.schedules delete `
    --id lab04-demo
```

Inspect Temporal workflows and schedules:

```powershell
temporal workflow list

temporal schedule list
```

Schedules should be paused after completing a demonstration to avoid unnecessary report generation and LLM consumption.

## 17. Test Corpus

The Lab 04 fixtures are stored in:

```text
test_data/lab04/
```

### Initial Integration Fixtures

| File | Topic |
|---|---|
| `initial_arrivals/workflow_recovery.md` | Durable workflow execution and recovery |
| `initial_arrivals/hybrid_retrieval.md` | Hybrid information retrieval |
| `corpus_growth/differential_privacy.md` | Differential privacy |

### Final Demonstration Fixtures

| File | Topic |
|---|---|
| `final_demo/distributed_consensus.md` | Distributed consensus and Raft |
| `final_demo/retrieval_reranking.md` | Cross-encoder reranking and retrieval evaluation |
| `final_demo/marine_bioacoustics.md` | Underwater acoustic monitoring |

The marine bioacoustics document was introduced after the first scheduled report to demonstrate corpus growth and new-topic discovery.

### Supplementary Ingestion Fixtures

The supplementary verification uses three additional documents
under `test_data/lab04/final_ingestion/`:

| File | Topic | Verification control code |
|---|---|---|
| `graph_message_passing.md` | Graph neural networks | `LAB04-FINAL-GNN-01` |
| `hnsw_graph_search.md` | Approximate nearest-neighbor search | `LAB04-FINAL-HNSW-02` |
| `event_sourcing_recovery.md` | Event sourcing and durable recovery | `LAB04-FINAL-RECOVERY-03` |

These documents were introduced automatically through the detector.
The third document was used to verify recovery after a forced
worker interruption during ingestion.

## 18. Reproducing the Demonstration

The final recorded demonstration reused the existing Lab 03/04 corpus and infrastructure.

The submitted workspace represents the final corpus, not the pre-demonstration state.

For a new installation, use the Lab 03 corpus preparation and indexing instructions in `README_LAB03.md` before starting Lab 04 automation. Exact historical document identities and report hashes are not expected to be reproduced by an independent execution.

When repeating the demonstration against the submitted final workspace, use fresh input paths and new test documents to avoid reprocessing existing arrivals.

### 18.1 Add Two Documents Automatically

Start the Temporal server, worker, and detector.

Create an input directory:

```powershell
New-Item -ItemType Directory -Force `
    workspace/input/lab04_demo | Out-Null
```

Copy the first two fixtures using temporary extensions:

```powershell
Copy-Item `
    test_data/lab04/final_demo/distributed_consensus.md `
    workspace/input/lab04_demo/distributed_consensus.tmp

Move-Item `
    workspace/input/lab04_demo/distributed_consensus.tmp `
    workspace/input/lab04_demo/distributed_consensus.md

Copy-Item `
    test_data/lab04/final_demo/retrieval_reranking.md `
    workspace/input/lab04_demo/retrieval_reranking.tmp

Move-Item `
    workspace/input/lab04_demo/retrieval_reranking.tmp `
    workspace/input/lab04_demo/retrieval_reranking.md
```

Wait for the automatically submitted workflows to complete:

```powershell
temporal workflow list
```

Inspect the catalog:

```powershell
$catalog = Get-Content workspace/catalog.json `
    -Raw -Encoding UTF8 | ConvertFrom-Json

$catalog |
    Where-Object {
        $_.original_path -like "input/lab04_demo/*"
    } |
    Select-Object document_id, current_path, `
        hierarchical_indexing_status
```

### 18.2 Verify Searchability

Search the L2 index using a known control code:

```powershell
$body = @{
    query = @{
        match_phrase = @{
            text = "LAB04-FINAL-CONSENSUS-01"
        }
    }
} | ConvertTo-Json -Depth 10

Invoke-RestMethod `
    -Uri "http://localhost:9200/lab03_l2/_search" `
    -Method Post `
    -ContentType "application/json" `
    -Body $body
```

Verify the returned document identity, path, fragment text, and source line range.

The second fixture contains the control code:

```text
LAB04-FINAL-RERANKING-02
```

When repeating against an existing final corpus, restrict the query to the newly ingested document identity if the same control code is already present.

### 18.3 Generate the First Scheduled Report

Create the Temporal Schedule:

```powershell
python -m corpus_automation.schedules create `
    --id lab04-demo `
    --seconds 300 `
    --tokens 600000
```

Wait for the first scheduled TopicWorkflow to complete.

Pause the schedule:

```powershell
python -m corpus_automation.schedules pause `
    --id lab04-demo
```

Inspect the report history:

```powershell
Get-Content workspace/topic_reports.json -Raw
```

Open the first report using its L0 `current_path` and record its SHA256 hash.

### 18.4 Add a New Topic

After the first report completes, add the marine bioacoustics fixture:

```powershell
Copy-Item `
    test_data/lab04/final_demo/marine_bioacoustics.md `
    workspace/input/lab04_demo/marine_bioacoustics.tmp

Move-Item `
    workspace/input/lab04_demo/marine_bioacoustics.tmp `
    workspace/input/lab04_demo/marine_bioacoustics.md
```

Wait for automatic ingestion and verify the document's L0/L1/L2 records.

For a repeated demonstration against a corpus already containing marine bioacoustics, select a genuinely new topic instead.

### 18.5 Generate the Second Report and Interrupt the Worker

Resume the schedule:

```powershell
python -m corpus_automation.schedules resume `
    --id lab04-demo
```

Wait until the next TopicWorkflow starts and the worker reports nonzero analysis progress.

Pause the schedule to prevent additional scheduled executions.

Identify the correct Python worker process:

```powershell
Get-CimInstance Win32_Process |
    Where-Object {
        $_.CommandLine -match "corpus_automation\.worker"
    } |
    Select-Object ProcessId, ParentProcessId, CommandLine
```

Terminate only the identified worker process:

```powershell
Stop-Process -Id <WORKER_PID> -Force
```

Replace `<WORKER_PID>` with the actual worker process ID.

Do not stop Elasticsearch or the Temporal server.

Restart the worker:

```powershell
python -u -m corpus_automation.worker
```

Verify that:

- The same workflow and run identities are retained.
- The Activity attempt number increases.
- The same persistent harness task is loaded.
- Completed analysis progress is retained.
- Accumulated token and tool usage is preserved.
- The second report is eventually published.

### 18.6 Verify Report History

Check that the second report contains the newly introduced topic and supporting evidence.

Verify that the first report remains unchanged by comparing its SHA256 hash with the recorded baseline.

Inspect the report history and latest pointer.

The final recorded demonstration also directly replayed the publication function and compared report identities, file hashes, catalog contents, history, and Elasticsearch counts.

### 18.7 Reproduce Ingestion Worker Recovery

Use a new document and a fresh input path, following the temporary-file/rename protocol in Section 18.1. The recorded experiment used `test_data/lab04/final_ingestion/event_sourcing_recovery.md` on a corpus that did not yet contain it.

Monitor the worker output. After organization and catalog registration, terminate the actual worker Python process when `STAGE: index` appears, before Elasticsearch writes begin. The interruption window is short; if the workflow has already completed, use another fresh document. Keep Temporal and Elasticsearch running, then restart the worker as in Section 18.5.

Verify the same workflow/run/task/document identities, an increased Activity attempt, preserved resource counters, one catalog entry, matching source hashes, and successful L1/L2 indexing and retrieval. Check that the input file has been moved and that the workflow completes. Use the audit command in Section 22 to verify consistency.

## 19. Final Demonstration Results

The results in this section describe the original final
demonstration on December 16, 2026. A subsequent supplementary
ingestion experiment on December 17, 2026 extended the corpus
from 60 to 63 documents and from 429 to 453 L2 fragments.

The supplementary results are documented in Section 26.
The historical topic reports and their original coverage
statistics remain unchanged.

The original demonstration reused the existing corpus and introduced three new source documents and two new scheduled reports.



### Corpus Growth

| Stage | L0 documents | L1 records | L2 fragments |
|---|---:|---:|---:|
| Initial corpus | 55 | 55 | 317 |
| After first two arrivals | 57 | 57 | 325 |
| After first scheduled report | 58 | 58 | 377 |
| After third arrival | 59 | 59 | 382 |
| After second scheduled report | 60 | 60 | 429 |

At the end of the original demonstration, the corpus contained 56 source documents and four generated reports, including two reports from the earlier integration demonstration.

### Workflow Results

| Workflow type | Completed |
|---|---:|
| Automatic ingestion | 3 |
| Scheduled topic analysis | 2 |
| Total | 5 |

All five workflows in the final demonstration completed.

### Report Coverage

| Metric | First report | Second report |
|---|---:|---:|
| Frozen source scope | 55 | 56 |
| Successfully analyzed | 54 | 55 |
| Explicit omissions | 1 | 1 |
| Coverage | 98.18% | 98.21% |
| Report status | Partial | Partial |

Both reports explicitly identify the empty source document:

```text
data/misc/empty.txt
```

The reports are marked partial rather than incorrectly claiming complete corpus coverage.

### Topic Discovery

The first report was published before the marine bioacoustics document arrived.

The second report contains evidence related to:

- Passive underwater acoustic monitoring.
- Acoustic signal analysis using spectrograms.
- Marine biodiversity estimation.
- Environmental noise impact.

The first report does not contain the new bioacoustics topic.

Both demonstration report hashes were verified against their recorded identities and catalog hashes; the first report was also checked for preservation after the second report.

## 20. Retry and Recovery Results

### Automatic Ingestion Retry

The distributed consensus ingestion encountered an actual LLM connection failure after document organization.

Temporal retried the Activity.

The resumed execution retained its harness task identity and continued indexing without repeating the completed organization stage.

The document was successfully indexed with one L1 record and four L2 fragments.

### First Scheduled Report Retry

The first scheduled topic analysis encountered an LLM connection failure after reaching 53 of 55 source documents.

The subsequent Activity attempt resumed the same durable analysis task.

The report was published with coverage of 54 out of 55 documents.

### Forced Worker Interruption

During the second scheduled analysis, the worker process was forcibly terminated after reaching 11 of 56 documents.

The Temporal server and Elasticsearch remained running.

After restarting the worker:

- The workflow identity remained unchanged.
- The workflow run identity remained unchanged.
- The Activity resumed on attempt 2.
- The harness task identity remained unchanged.
- Previously recorded analysis progress was retained.
- Accumulated resource usage was retained.

The second report was successfully published.

### Resource Usage

| Metric | First report | Second report |
|---|---:|---:|
| Configured token budget | 600,000 | 600,000 |
| Recorded input tokens | 73,065 | 73,048 |
| Recorded output tokens | 10,640 | 9,522 |
| Total recorded input/output tokens | 83,705 | 82,570 |
| Model calls | 55 | 56 |
| Failed model calls | 1 | 1 |
| Tool calls | 242 | 246 |

These totals represent recorded input and output token usage. The harness also maintains estimates and reservations separately.

No manual token-budget increase was required during the final demonstration.

## 21. Report Identities

### First Final-Demonstration Report

Period:

```text
2026-12-16T20:30:00.102014+00:00
```

Document identity:

```text
topic-report-ed9081c71dbb889a73df7241a6b496d614122b75ecda058ddbfa9abf2985644b
```

SHA256:

```text
f4ab6962ef122cb308b5994621e6482e68b716738905f9d61d170917c29716e4
```

### Second Final-Demonstration Report

Period:

```text
2026-12-16T20:40:00.081737+00:00
```

Document identity:

```text
topic-report-956ba6d2c52cbb8c75bd031ec3bb4b0690f9b717becdd9b79721efc57236743f
```

SHA256:

```text
a5984bafe03cfac8ccca710c9ef27d2221c7c68590a91554aac07fc809928abc
```

Both reports can be located through their L0 catalog entries.

## 22. Corpus Audit

Run against the populated Elasticsearch instance:

```powershell
python -m hierarchical_retrieval.audit `
    --manifest test_data/lab04_manifest.json
```

Original demonstration result: 60 documents and 429 L2 fragments.

Final verification result:

```json
{
  "ok": true,
  "documents": 63,
  "fragments": 453
}
```

The manifest at `test_data/lab04_manifest.json` contains all 63 catalog documents. Independent verification confirmed unique document IDs and paths, existence of every catalog file, matching SHA-256 content hashes, and matching manifest IDs, paths, titles and hashes.

| Metadata field | Status | Documents |
|---|---|---:|
| `indexing_status` (legacy) | indexed | 12 |
| `indexing_status` (legacy) | not_indexed | 51 |
| `hierarchical_indexing_status` | indexed | 63 |

Legacy statuses were preserved during hierarchical metadata reconciliation. They are not a measure of L1/L2 indexing coverage.

For a fresh Elasticsearch installation, reconstruct the indexes using the existing Lab 03 corpus preparation and indexing functionality before running the audit. The manifest is verification data, not an Elasticsearch database dump. Exact reconstruction of the submitted final index from a fresh clone was not independently verified.

## 23. Automated Tests

```powershell
python -m pytest -q
python -m pip check
```

Original regression result: 261 passed in 48.49s.

Final regression and dependency results after the supplementary experiment:

```text
261 passed in 51.40s
No broken requirements found.
```

The live Temporal demonstration complements the automated tests with actual workflow execution, LLM calls, Elasticsearch operations, Activity retries and worker interruptions.

## 24. Execution Trace

The single final submission trace is `traces/lab04_submission_trace.txt` (437,792 bytes at consolidation).

| Part | Evidence |
|---|---|
| 1 | Original final demonstration: controller, detector, workers, report verification, metadata correction, audit and tests |
| 2 | Historical publication-idempotency verification from December 14 |
| 3 | Duplicate workflow rejection for the original demonstration |
| 4 | Final supplementary ingestion, worker recovery, independent document checks, duplicate rejection, catalog and manifest verification, audit and tests |

The four parts preserve the original execution evidence, including failures and recovery events. Source-file sizes and SHA-256 hashes identify the original logs. Concurrent terminal logs may overlap. The parts represent different experimental dates and corpus states, not one uninterrupted execution timeline.

Credential-pattern scans of the original main and supplementary traces returned zero potential matches. Such scans are not exhaustive security audits.

## 25. Verification Summary

| Requirement | Result |
|---|---|
| Automatic detection, organization and Temporal ingestion | PASS |
| L0/L1/L2 indexing and searchability | PASS |
| Stable document identity and source integrity | PASS |
| Automatic hierarchical indexing metadata for new documents | PASS |
| Duplicate workflow rejection (SDK replay) | PASS |
| Real Temporal Schedule and two scheduled demonstration reports | PASS |
| Frozen analysis scope and subsequent new-topic discovery | PASS |
| Grounded L2 evidence and explicit omissions | PASS |
| Previous report preservation, history and latest pointer | PASS |
| Activity failure and retry | PASS |
| Worker interruption during topic analysis | PASS |
| Worker interruption during ingestion before Elasticsearch writes | PASS |
| Persistent harness progress and resource accounting | PASS |
| Publication replay | PASS |
| Final hierarchical corpus audit | PASS |
| Final manifest consistency | PASS |
| Local document content hashes | 63/63 PASS |
| Original demonstration Git-staged document hashes | 60/60 PASS |
| Final hierarchical indexing coverage | 63/63 |
| Automated regression tests | 261/261 PASS |
| Dependency verification | PASS |

The `.gitattributes` configuration preserves exact corpus and trace bytes, preventing Git line-ending conversion from invalidating content hashes. Final Git-staged verification for the expanded corpus is a submission packaging check, separate from the recorded live experiments.

## 26. Final Supplementary Ingestion and Recovery Verification

On December 17, 2026 (local time, UTC+3), an additional experiment used implementation commit `4d87a99` to verify automatic hierarchical indexing metadata and actual worker recovery during ingestion.

### 26.1 Automatic Document Ingestion

Three new documents arrived through the existing detector without manual invocation of the ingestion agent.

| Document | L1 records | L2 fragments | Activity attempts |
|---|---:|---:|---:|
| `graph_message_passing.md` | 1 | 6 | 1 |
| `hnsw_graph_search.md` | 1 | 9 | 1 |
| `event_sourcing_recovery.md` | 1 | 9 | 2 |
| Total | 3 | 24 | |

All three were organized, registered, indexed and independently retrieved. Each received `hierarchical_indexing_status: indexed` automatically, without manual metadata correction.

### 26.2 Forced Worker Interruption During Ingestion

The worker was forcibly terminated while processing `event_sourcing_recovery.md`, after organization and L0 registration but before Elasticsearch writes began. Temporal and Elasticsearch remained running. At interruption, the document had one catalog entry, the indexing stage was pending, and the workflow remained running.

After restart, Temporal retried the Activity. The completed organization stage was not repeated; the persistent harness resumed at indexing.

| Property | Value |
|---|---|
| Workflow ID | `lab04-ingest-8bd3848b61f2453c695633873b59396e5a7028bf602fe25d2197c9ea320728f4` |
| Run ID | `01a280be-7032-71ba-8f91-ea96b3a1926c` |
| Harness task ID | Same as workflow ID |
| Document ID | `86e72726-d999-42c5-88e8-ae22f342bc28` |
| Activity attempts | 1 → 2 |
| Token budget | 100,000 |
| Budget increases | None |
| Final status | Completed |

### 26.3 Persistent Resource Accounting

| Resource | At recovery | At completion |
|---|---:|---:|
| Input tokens | 2,837 | 5,775 |
| Output tokens | 218 | 596 |
| Reserved tokens | 8,731 | 0 |
| Estimated tokens | 0 | 8,731 |
| Model calls | 4 | 7 |
| Steps | 4 | 7 |
| Tool calls | 3 | 6 |
| Failed model calls | 0 | 1 |

The interrupted model-call reservation was conservatively converted to estimated usage, not reported as measured token consumption. The budget was neither reset nor increased. The recovered ingestion produced one L1 record and nine L2 fragments.

### 26.4 Independent Verification and Duplicate Rejection

| Document ID | Current path | Control code | Source lines |
|---|---|---|---|
| `5fe21e2c-2329-498c-99b8-c286a3f97796` | `data/graph_neural_networks/graph_message_passing.md` | `LAB04-FINAL-GNN-01` | 20–21 |
| `e8364a7a-75c5-4b23-adcb-520e451fbeb8` | `data/vector_search/hnsw_graph_search.md` | `LAB04-FINAL-HNSW-02` | 40–41 |
| `86e72726-d999-42c5-88e8-ae22f342bc28` | `data/event_sourcing/event_sourcing_recovery.md` | `LAB04-FINAL-RECOVERY-03` | 37–38 |

All three passed independent checks for unique catalog entries, automatic hierarchical metadata, identical fixture/organized/catalog SHA-256 hashes, exact index counts and retrieval of the correct document identity, path, text and line range.

The duplicate check resubmitted each deterministic workflow ID through the Temporal SDK with `WorkflowIDReusePolicy.REJECT_DUPLICATE`. All three submissions were rejected. Catalog, Elasticsearch and completed-workflow counts remained unchanged.

### 26.5 Final Corpus State

| Metric | Original demonstration | Final corpus |
|---|---:|---:|
| L0 documents | 60 | 63 |
| L1 records | 60 | 63 |
| L2 fragments | 429 | 453 |
| Source documents | 56 | 59 |
| Generated topic reports | 4 | 4 |
| Completed ingestion workflows | 3 | 6 |
| Completed topic workflows | 2 | 2 |
| Total completed workflows | 5 | 8 |
| Pending input files | 0 | 0 |
| Hierarchically indexed documents (after reconciliation) | 60/60 | 63/63 |
| Regression tests passed | 261 | 261 |

All eight workflows in the recorded final experiment history were completed, both schedules were paused, and the input directory was empty. Existing reports were not regenerated; their coverage describes their original frozen scopes.

## 27. Limitations and Verification Notes

- The demonstration reused an existing corpus rather than an empty installation. Exact fresh-clone reconstruction of the final index was not independently verified.
- Both scheduled demonstration reports have partial coverage because one source document is empty.
- LLM-generated topic labels may exhibit semantic overlap or imperfect grouping despite valid supporting quotations.
- The original demonstration verified ingestion recovery through an actual Activity failure and retry, and forced worker interruption during topic analysis. The supplementary experiment also verified forced worker interruption during ingestion, before Elasticsearch writes began. Interruption halfway through an Elasticsearch write was not independently demonstrated.
- The supplementary controller transcript does not contain the explicit force-termination command. Recovery is evidenced by the original and restarted worker logs, preserved identities, Activity attempt 2 and post-recovery verification.
- Duplicate rejection was tested through SDK workflow replay rather than a second physical file arrival.
- Original duplicate-rejection and publication-replay outputs were not reliably captured by PowerShell transcription; separate recorded verification evidence is included in Parts 2 and 3. Publication replay directly invoked the publication operation, not a new scheduled workflow.
- Hierarchical indexing metadata was corrected after the original functional demonstration. Existing metadata was reconciled after a successful audit. The supplementary experiment verified automatic metadata updates for new documents, and all 261 tests passed again.
- File stability detection is heuristic. Temporary-file creation followed by atomic rename is recommended.
- Document replacement and deletion synchronization are outside the laboratory scope.
- The Temporal development server and unsecured local Elasticsearch configuration are intended for laboratory use, not production deployment.

## 28. Conclusion

Lab 04 integrates durable Temporal orchestration with the existing LLM-based document organization, agent harness and hierarchical retrieval architecture without replacing the established agents.

The implementation demonstrates automatic ingestion, scheduled grounded topic analysis, corpus growth, bounded retries, worker recovery during ingestion and topic analysis, persistent resource accounting, duplicate rejection and idempotent report publication.

The final verified corpus contains 63 hierarchically indexed documents, 63 L1 records and 453 L2 fragments, including 59 source documents and four generated topic reports. All 261 automated tests pass, dependency verification reports no broken requirements, and the final hierarchical audit reports no consistency errors.

Complete execution evidence is provided in `traces/lab04_submission_trace.txt`.
