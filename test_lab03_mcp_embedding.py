import asyncio
import os
import sys
import time
from pathlib import Path

from langchain_mcp_adapters.client import MultiServerMCPClient


async def main():
    workspace = Path("workspace").resolve()

    client = MultiServerMCPClient({
        "es": {
            "command": sys.executable,
            "args": [
                str(workspace / "mcp_es_server.py")
            ],
            "transport": "stdio",
            "env": {
                **os.environ,
                "WORKSPACE": str(workspace),
                "LAB03_ENABLE_INDEXING": "1",
                "ELASTIC_INDEX": "lab03_legacy_excerpts",
                "HF_HUB_OFFLINE": "1",
                "TRANSFORMERS_OFFLINE": "1",
                "OMP_NUM_THREADS": "1",
                "MKL_NUM_THREADS": "1",
                "TOKENIZERS_PARALLELISM": "false"
            }
        }
    })

    tools = await client.get_tools()

    print("MCP connection successful")

    print(
        "Available tools:",
        [tool.name for tool in tools]
    )

    start = time.perf_counter()

    async with client.session("es") as session:
        result = await asyncio.wait_for(
            session.call_tool(
                "embedding_probe",
                arguments={}
            ),
            timeout=100
        )

        print("Result:", result)
        print("Elapsed:", time.perf_counter() - start)


if __name__ == "__main__":
    asyncio.run(main())