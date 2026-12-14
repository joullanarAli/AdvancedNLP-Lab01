"""Standalone inference process; no MCP transport handles are inherited."""
import json
import sys
from pathlib import Path
from hierarchical_retrieval.embeddings import Embedder

if __name__ == '__main__':
    request, response = map(Path, sys.argv[1:])
    texts = json.loads(request.read_text(encoding='utf-8'))
    vectors = Embedder().encode(texts)
    response.write_text(json.dumps(vectors, allow_nan=False), encoding='utf-8')
