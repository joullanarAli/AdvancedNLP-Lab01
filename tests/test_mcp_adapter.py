
"""
Verify real MCP communication using the Lab 2 dependencies.

This test is read-only and uses the existing Lab 2 index.
"""

import asyncio
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from langchain_mcp_adapters.client import MultiServerMCPClient


ROOT = Path(__file__).resolve().parents[1]

load_dotenv(ROOT / ".env")

WORKSPACE = (ROOT / "workspace").resolve()


def unpack_result(result):
    """Decode common MCP adapter response formats."""

    if isinstance(result, dict):
        return result

    if isinstance(result, str):
        return json.loads(result)

    if isinstance(result, list):
        for block in result:
            if isinstance(block, dict):
                if block.get("type") == "text":
                    return json.loads(block["text"])

    raise TypeError(
        f"Unsupported MCP result format: {type(result)}"
    )


async def verify_mcp_adapter():

    env = {
        **os.environ,
        "WORKSPACE": str(WORKSPACE),
        "ELASTIC_INDEX": "lab02_excerpts",
        "ELASTIC_URL": "http://localhost:9200",
    }

    client = MultiServerMCPClient({
        "es": {
            "command": sys.executable,
            "args": [
                str(WORKSPACE / "mcp_es_server.py")
            ],
            "transport": "stdio",
            "env": env,
        }
    })

    print("=== MCP tool discovery ===")

    tools = await asyncio.wait_for(
        client.get_tools(),
        timeout=30,
    )

    tool_map = {
        tool.name: tool
        for tool in tools
    }

    expected = {
        "count_excerpts",
        "search_excerpts",
        "upsert_excerpts",
        "update_path",
    }

    print("Discovered tools:", sorted(tool_map))

    assert set(tool_map) == expected

    print("[PASS] All four MCP tools discovered")

    print("\n=== Read-only count test ===")

    raw_count = await asyncio.wait_for(
        tool_map["count_excerpts"].ainvoke({}),
        timeout=30,
    )

    print("Raw result type:", type(raw_count).__name__)
    print("Raw count result:", raw_count)

    count_result = unpack_result(raw_count)

    assert count_result["ok"] is True
    assert count_result["count"] == 8

    print("[PASS] Lab 2 index contains eight excerpts")

    print("\n=== Read-only search test ===")

    raw_search = await asyncio.wait_for(
        tool_map["search_excerpts"].ainvoke({
            "query": "BM25",
            "size": 5,
        }),
        timeout=30,
    )

    print("Raw search result:", raw_search)

    search_result = unpack_result(raw_search)

    assert search_result["ok"] is True

    print("[PASS] MCP search returned successfully")

    print("\n=== MCP adapter verification ===")
    print("Stdio transport: PASSED")
    print("Tool discovery: PASSED")
    print("Remote count invocation: PASSED")
    print("Remote search invocation: PASSED")
    print("ALL MCP ADAPTER ASSERTIONS PASSED")


def test_mcp_adapter():
    asyncio.run(verify_mcp_adapter())


if __name__ == "__main__":
    test_mcp_adapter()
