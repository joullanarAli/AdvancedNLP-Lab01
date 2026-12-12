
import asyncio, sys, os, pathlib
from langchain_mcp_adapters.client import MultiServerMCPClient

WORKSPACE = pathlib.Path(r"D:\2025-2026\S3\AdvancedNLP\workspace")
ES_INDEX  = os.getenv("ELASTIC_INDEX", "lab01_excerpts")

async def main():
    async with MultiServerMCPClient({
        "es": {
            "command": sys.executable,
            "args": [str(WORKSPACE / "mcp_es_server.py")],
            "transport": "stdio",
            "env": {**os.environ,
                    "ELASTIC_URL": os.getenv("ELASTIC_URL", "http://localhost:9200"),
                    "ELASTIC_INDEX": ES_INDEX},
        }
    }) as client:
        tools = client.get_tools()
        print("MCP tools:", [t.name for t in tools])

if __name__ == "__main__":
    asyncio.run(main())
