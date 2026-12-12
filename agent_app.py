import asyncio, sys, os, pathlib, json, datetime, re
from dotenv import load_dotenv

# Tee stdout to a fresh timestamped trace file
_trace_dir = pathlib.Path("traces")
_trace_dir.mkdir(exist_ok=True)
_log_path = _trace_dir / f"demo_session_{datetime.datetime.now():%Y%m%d_%H%M%S}.txt"
_trace_file = open(_log_path, "w", encoding="utf-8", buffering=1)

class _Tee:
    def __init__(self, *streams): self.streams = streams
    def write(self, data):
        for s in self.streams:
            try: s.write(data); s.flush()
            except Exception: pass
    def flush(self):
        for s in self.streams:
            try: s.flush()
            except Exception: pass

sys.stdout = _Tee(sys.__stdout__, _trace_file)
print(f"[trace] writing to {_log_path}")

load_dotenv()

from langchain_core.globals import set_debug, set_verbose
set_debug(False)
set_verbose(False)

from langchain_core.messages import HumanMessage, AIMessage, ToolMessage
from langgraph.prebuilt import create_react_agent
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_ollama import ChatOllama
from tools import file_tools, skill_tools

WORKSPACE = pathlib.Path(
    os.getenv("WORKSPACE", r"D:\2025-2026\S3\AdvancedNLP\workspace")
).resolve()
ES_INDEX = os.getenv("ELASTIC_INDEX", "lab01_excerpts")
PROMPT = pathlib.Path("prompts/system_prompt.txt").read_text(encoding="utf-8")


# ---------- Turn inspection helpers ----------

def _turn_moved_files(messages, start_idx):
    return any(
        isinstance(m, ToolMessage) and m.name == "move" and '"ok": true' in str(m.content)
        for m in messages[start_idx:]
    )

def _turn_wrote_catalog(messages, start_idx):
    return any(
        isinstance(m, AIMessage) and m.tool_calls
        and any(tc["name"] == "write" and "catalog" in str(tc["args"]).lower()
                for tc in m.tool_calls)
        for m in messages[start_idx:]
    )

def _turn_cat_count(messages, start_idx):
    return sum(
        1 for m in messages[start_idx:]
        if isinstance(m, AIMessage) and m.tool_calls
        for tc in m.tool_calls if tc["name"] == "cat"
    )

def _turn_move_count(messages, start_idx):
    return sum(
        1 for m in messages[start_idx:]
        if isinstance(m, AIMessage) and m.tool_calls
        for tc in m.tool_calls if tc["name"] == "move"
    )

def _turn_printed_toolcall_as_text(messages, start_idx):
    """Detect literal '<tool_call>' text in any AI message content."""
    for m in messages[start_idx:]:
        if isinstance(m, AIMessage) and m.content:
            text = str(m.content)
            if "<tool_call>" in text or '{"name": "write"' in text or '"arguments":' in text:
                # Only flag if no actual tool_calls on this message
                if not m.tool_calls:
                    return True
    return False

def _turn_moved_ids(messages, start_idx):
    """Set of document_ids successfully moved this turn."""
    ids = set()
    for m in messages[start_idx:]:
        if isinstance(m, ToolMessage) and m.name == "move":
            try:
                obj = json.loads(str(m.content))
                if obj.get("ok") and obj.get("document_id"):
                    ids.add(obj["document_id"])
            except Exception:
                pass
    return ids


# ---------- File state helpers (ground truth) ----------

def _files_remaining_in_input():
    inp = WORKSPACE / "input"
    if not inp.exists():
        return []
    return sorted(str(p.relative_to(WORKSPACE)) for p in inp.rglob("*") if p.is_file())

def _catalog_exists():
    return (WORKSPACE / "catalog.json").is_file()


# ---------- Agent construction ----------

async def build_agent():
    try:
        import httpx
        httpx.get("http://localhost:11434/api/tags", timeout=2.0).raise_for_status()
    except Exception as e:
        raise SystemExit(
            f"Ollama not reachable at http://localhost:11434 ({e}). Start: ollama serve"
        ) from e

    client = MultiServerMCPClient({
        "es": {
            "command": sys.executable,
            "args": [str(WORKSPACE / "mcp_es_server.py")],
            "transport": "stdio",
            "env": {
                **os.environ,
                "ELASTIC_URL": os.getenv("ELASTIC_URL", "http://localhost:9200"),
                "ELASTIC_INDEX": ES_INDEX,
                "WORKSPACE": str(WORKSPACE),
            },
        }
    })
    mcp_tools = await client.get_tools()
    all_tools = file_tools + skill_tools + mcp_tools
    print("Bound tools:", sorted(t.name for t in all_tools))

    # llm = ChatOllama(
    #     model=os.getenv("OLLAMA_MODEL", "qwen2.5:7b-instruct"),
    #     temperature=0,
    #     num_ctx=8192,
    # )
    from langchain_openai import ChatOpenAI

    token = os.getenv("ITMO_LLM_TOKEN")
    if not token:
        raise SystemExit("ITMO_LLM_TOKEN is missing. Check .env / your shell.")

    llm = ChatOpenAI(
        model="qwen3.8-27b",
        base_url="http://10.32.2.11:35000/v1",
        api_key=os.getenv("ITMO_LLM_TOKEN"),
        temperature=0.1,
        max_tokens=4096,
    )
    # print(f"LLM: {getattr(llm, 'model', '?')}")
    print(f"LLM: {llm.model_name}")


    agent = create_react_agent(llm, all_tools, state_modifier=PROMPT)
    return agent, client, mcp_tools


def _print_delta(messages, start_idx):
    for m in messages[start_idx:]:
        if isinstance(m, AIMessage) and m.tool_calls:
            for tc in m.tool_calls:
                print(f"  [tool_call] {tc['name']}({tc['args']})")
        if isinstance(m, ToolMessage):
            body = str(m.content)
            if len(body) > 240:
                body = body[:240] + "…"
            print(f"  [tool_result {m.name}] {body}")
        if isinstance(m, AIMessage) and m.content and not m.tool_calls:
            txt = str(m.content)
            # Print final text response if it isn't just a printed tool call
            if "<tool_call>" not in txt and len(txt.strip()) > 0:
                print(f"  [agent text] {txt[:200]}{'…' if len(txt) > 200 else ''}")


async def _continue_with(agent, history, prompt_text, max_rec=40):
    """Append a HumanMessage and re-invoke; return updated history."""
    prev_len = len(history)
    history.append(HumanMessage(content=prompt_text))
    st = await agent.ainvoke({"messages": history}, config={"recursion_limit": max_rec})
    new_history = st["messages"]
    _print_delta(new_history, prev_len + 1)
    return new_history



async def persist_catalog_from_moves(messages, mcp_tools):
    """Update catalog and synchronize paths for previously catalogued documents."""

    catalog_path = WORKSPACE / "catalog.json"

    if catalog_path.exists():
        try:
            catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            raise RuntimeError("Existing catalog.json is invalid or unreadable.")
    else:
        catalog = []

    if not isinstance(catalog, list):
        raise RuntimeError("catalog.json must contain a JSON list.")

    update_path_tool = next(
        (tool for tool in mcp_tools if tool.name == "update_path"),
        None,
    )

    if update_path_tool is None:
        raise RuntimeError("MCP update_path tool was not found.")

    sync_reports = []
    catalog_changed = False

    # Map tool-call IDs to their arguments so each MCP result
    # can be matched with the excerpts submitted in that call.
    upsert_calls = {}

    for message in messages:
        if not isinstance(message, AIMessage):
            continue

        for tool_call in message.tool_calls:
            if tool_call.get("name") == "upsert_excerpts":
                upsert_calls[tool_call.get("id")] = (
                    tool_call.get("args", {})
                )

    # Aggregate indexing results by document across this turn.
    indexing_totals = {}
    indexing_successes = {}


    for message in messages:
        if not isinstance(message, ToolMessage) or message.name != "move":
            continue

        try:
            result = json.loads(message.content)
        except (TypeError, json.JSONDecodeError):
            continue

        if not result.get("ok"):
            continue

        catalog_changed = True
        source = result["source"].replace("\\", "/")
        destination = result["destination"].replace("\\", "/")
        document_id = result["document_id"]

        # Find the existing record by stable ID or previous path.
        existing = next(
            (
                item for item in catalog
                if item.get("document_id") == document_id
                or item.get("current_path") == source
            ),
            None,
        )

        was_catalogued = existing is not None

        if existing:
            # Preserve the document's identity and existing metadata.
            existing["document_id"] = document_id
            existing["current_path"] = destination
            existing["category"] = destination.split("/")[1]

            if result.get("content_hash"):
                existing["content_hash"] = result["content_hash"]

            if result.get("classification_confidence") is not None:
                existing["classification_confidence"] = (
                    result["classification_confidence"]
                )

            if result.get("classification_reason"):
                existing["classification_reason"] = (
                    result["classification_reason"].strip()
                )

        else:
            # A newly organized document.
            entry = {
                "document_id": document_id,
                "original_path": source,
                "current_path": destination,
                "title": pathlib.Path(destination).stem.replace(
                    "_", " "
                ).title(),
                "category": destination.split("/")[1],
                "content_hash": result["content_hash"],
                "classification_confidence": result.get(
                    "classification_confidence"
                ),
                "classification_reason": result.get(
                    "classification_reason", ""
                ),
                "indexing_status": "not_indexed",
                "note": "",
            }

            catalog.append(entry)
            existing = entry

        # Synchronize Elasticsearch only for documents that were
        # already present in the catalog before this move.
        if was_catalogued:
            try:
                sync_result = await update_path_tool.ainvoke({
                    "document_id": document_id,
                    "new_path": destination,
                })

                if isinstance(sync_result, str):
                    try:
                        sync_result = json.loads(sync_result)
                    except json.JSONDecodeError:
                        sync_result = {"ok": False, "error": sync_result}

                if sync_result.get("ok") and sync_result.get("updated", 0) > 0:
                    existing["elasticsearch_sync_status"] = "synced"
                    existing["elasticsearch_sync_error"] = ""
                elif sync_result.get("ok"):
                    existing["elasticsearch_sync_status"] = (
                        "no_matching_excerpts"
                    )
                    existing["elasticsearch_sync_error"] = (
                        "Elasticsearch found no excerpt records for this document ID."
                    )
                else:
                    existing["elasticsearch_sync_status"] = "failed"
                    existing["elasticsearch_sync_error"] = str(
                        sync_result.get("error", "Unknown synchronization error")
                    )

                sync_reports.append({
                    "document_id": document_id,
                    "destination": destination,
                    "result": sync_result,
                })

            except Exception as e:
                existing["elasticsearch_sync_status"] = "failed"
                existing["elasticsearch_sync_error"] = str(e)

                sync_reports.append({
                    "document_id": document_id,
                    "destination": destination,
                    "result": {"ok": False, "error": str(e)},
                })

        # Process confirmed Elasticsearch indexing results.
    for message in messages:
        if not isinstance(message, ToolMessage):
            continue

        if message.name != "upsert_excerpts":
            continue

        # Match this result to the original upsert_excerpts call.
        call_args = upsert_calls.get(message.tool_call_id, {})
        excerpts = call_args.get("excerpts", [])

        if not isinstance(excerpts, list) or not excerpts:
            continue

        # Parse the MCP tool result.
        try:
            if isinstance(message.content, str):
                result = json.loads(message.content)
            elif isinstance(message.content, dict):
                result = message.content
            else:
                continue
        except (TypeError, json.JSONDecodeError):
            print("[indexing] Could not parse upsert_excerpts result")
            continue

        if not result.get("ok"):
            print(
                "[indexing] Elasticsearch upsert failed:",
                result.get("error", "Unknown error"),
            )
            continue

        # Count submitted excerpts per document.
        for excerpt in excerpts:
            document_id = excerpt.get("document_id")

            if not document_id:
                continue

            indexing_totals[document_id] = (
                indexing_totals.get(document_id, 0) + 1
            )

        # Count only excerpts explicitly confirmed by Elasticsearch.
        successful_ids = set(result.get("indexed_excerpt_ids", []))

        for excerpt in excerpts:
            document_id = excerpt.get("document_id")
            excerpt_id = excerpt.get("excerpt_id")

            if (
                document_id
                and excerpt_id
                and excerpt_id in successful_ids
            ):
                indexing_successes[document_id] = (
                    indexing_successes.get(document_id, 0) + 1
                )

    # Update catalog status for documents involved in indexing.
    for document_id, total in indexing_totals.items():
        entry = next(
            (
                item for item in catalog
                if item.get("document_id") == document_id
            ),
            None,
        )

        if entry is None:
            print(
                f"[indexing] document not found in catalog: {document_id}"
            )
            continue

        successful = indexing_successes.get(document_id, 0)

        if successful == total:
            status = "indexed"
        elif successful > 0:
            status = "partially_indexed"
        else:
            status = "not_indexed"

        if entry.get("indexing_status") != status:
            entry["indexing_status"] = status
            catalog_changed = True

        print(
            f"[indexing] {entry.get('current_path')}: "
            f"{successful}/{total} excerpts indexed "
            f"({status})"
        )

    # write_tool = next(
    #     tool for tool in file_tools if tool.name == "write"
    # )

    # write_result = write_tool.invoke({
    #     "path": "catalog.json",
    #     "content": json.dumps(catalog, indent=2, ensure_ascii=False),
    # })

    # print("[catalog]", write_result)

    # for report in sync_reports:
    #     print("[elasticsearch sync]", report)

    # return write_result
    if not catalog_changed:
        print("[catalog] unchanged (no successful moves)")
        return {
            "ok": True,
            "path": "catalog.json",
            "mode": "unchanged",
            "reason": "No successful moves in this turn",
        }
    catalog_content = json.dumps(catalog, indent=2, ensure_ascii=False)

    tmp_path = catalog_path.with_name("catalog.json.tmp")
    tmp_path.write_text(catalog_content, encoding="utf-8")
    tmp_path.replace(catalog_path)

    write_result = {
        "ok": True,
        "path": "catalog.json",
        "mode": "overwrite",
        "bytes": len(catalog_content.encode("utf-8")),
    }

    print("[catalog]", write_result)
    return write_result


async def main():
    agent, _client, mcp_tools = await build_agent()
    history = []
    print("\n=== File Organizer CLI (type 'exit' to quit) ===")
    try:
        
        while True:
            try:
                raw_user = input("\nYou: ")
            except (EOFError, KeyboardInterrupt):
                break

            user = raw_user.strip()

            if user.lower() in {"exit", "quit"}:
                break
            if not user:
                continue

            # Record the exact terminal input in the trace file.
            timestamp = datetime.datetime.now().isoformat(timespec="seconds")
            _trace_file.write(
                f"\n[{timestamp}] USER\n{raw_user}\n"
            )
            _trace_file.flush()


            history.append(HumanMessage(content=user))
            start_idx = len(history)

            # Record input state BEFORE the turn
            input_before = _files_remaining_in_input()
            if input_before:
                print(f"  [state] input has {len(input_before)} files before turn")

            try:
                state = await agent.ainvoke(
                    {"messages": history},
                    config={"recursion_limit": 80},
                )
            except Exception as e:
                print(f"\n[agent error] {type(e).__name__}: {e}")
                history.pop()
                continue

            history = state["messages"]

            _print_delta(history, start_idx)

            # -------- Enforcement loop (up to 4 passes) --------
            for pass_num in range(1, 5):
                input_after = _files_remaining_in_input()

                # All files have been moved
                if not input_after:
                    break

                missed = ", ".join(input_after)

                print(
                    f"\n[enforce {pass_num}] "
                    f"{len(input_after)} file(s) still in input: {missed}"
                )

                history = await _continue_with(
                    agent,
                    history,
                    f"You have NOT finished. These files are still in input/ "
                    f"and must be moved: {missed}\n"
                    "Inspect every remaining file using cat or head before moving it. "
                    "Classify by actual content and primary purpose, not filename or original folder. "
                    "Follow the organize-files skill category definitions. "
                    "For every move, provide classification_confidence "
                    "(high, medium, or low) and classification_reason. "
                    "Empty files should go to misc with low confidence. "
                    "Use misc for genuinely ambiguous or unclassifiable files and explain why. "
                    "Do NOT print a plan — perform the tool calls.",
                    max_rec=40,
                )

            # -------- Persist catalog AFTER all moves --------
            await persist_catalog_from_moves(history[start_idx:],mcp_tools)
            final_input = _files_remaining_in_input()
            # print(f"\n[state] input has {len(final_input)} files after turn; catalog.json exists: {_catalog_exists()}")
            if input_before or final_input:
                print(
                    f"\n[state] input has {len(final_input)} files after turn; "
                    f"catalog.json exists: {_catalog_exists()}"
                )
            final = next(
                (m for m in reversed(history)
                 if isinstance(m, AIMessage) and m.content and not m.tool_calls),
                None,
            )
            print("\nAgent:", final.content if final else "(no text response)")
    finally:
        try:
            await _client.close()
        except Exception:
            pass


if __name__ == "__main__":
    asyncio.run(main())