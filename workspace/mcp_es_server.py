import os, pathlib, hashlib, datetime as dt, json, sys
from mcp.server.fastmcp import FastMCP
from elasticsearch import Elasticsearch

INDEX = os.getenv("ELASTIC_INDEX", "lab01_excerpts")
WORKSPACE = pathlib.Path(os.getenv("WORKSPACE", "./workspace")).resolve()
ES = Elasticsearch(os.getenv("ELASTIC_URL", "http://localhost:9200"), request_timeout=10, max_retries=0)

MAPPING = {"mappings": {"properties": {
    "excerpt_id":   {"type": "keyword"},
    "document_id":  {"type": "keyword"},
    "current_path": {"type": "keyword"},
    "original_path":{"type": "keyword"},
    "title":        {"type": "text"},
    "category":     {"type": "keyword"},
    "text":         {"type": "text"},
    "start_line":   {"type": "integer"},
    "end_line":     {"type": "integer"},
    "content_hash": {"type": "keyword"},
    "indexed_at":   {"type": "date"},
}}}


def _ensure_index() -> bool:
    try:
        if not ES.indices.exists(index=INDEX):
            ES.indices.create(index=INDEX, **MAPPING)
        return True
    except Exception as e:
        print(f"[mcp_es_server] WARNING: Elasticsearch unreachable: {e}", file=sys.stderr, flush=True)
        return False


def _document(document_id, current_path, require_catalog_path=True):
    if not isinstance(document_id, str) or not document_id:
        raise ValueError("missing document_id")
    if not isinstance(current_path, str):
        raise ValueError("missing current_path")
    raw = current_path.replace("\\", "/")
    path = pathlib.PurePosixPath(raw)
    if (path.is_absolute() or pathlib.PureWindowsPath(raw).drive
            or ".." in path.parts or len(path.parts) < 3 or path.parts[0] != "data"):
        raise ValueError("expected data/<category>/<filename>")
    p = (WORKSPACE / path).resolve()
    if p.relative_to(WORKSPACE).as_posix() != path.as_posix():
        raise ValueError("path alias or symlink is not allowed")
    if not p.is_file():
        raise ValueError("source file missing")
    catalog = json.loads((WORKSPACE / "catalog.json").read_text(encoding="utf-8"))
    matches = [r for r in catalog if r.get("document_id") == document_id]
    if len(matches) != 1:
        raise ValueError("document_id must identify exactly one catalog entry")
    entry = matches[0]
    if require_catalog_path and entry["current_path"].replace("\\", "/") != path.as_posix():
        raise ValueError("catalog path mismatch")
    data = p.read_bytes()
    if hashlib.sha256(data).hexdigest() != entry["content_hash"]:
        raise ValueError("catalog content_hash mismatch")
    return path, entry, data


def _validated_body(ex):
    path, entry, data = _document(ex.get("document_id"), ex.get("current_path"))
    if ex.get("content_hash") != entry["content_hash"]:
        raise ValueError("submitted content_hash mismatch")
    lines = data.decode("utf-8").splitlines()
    s, e = ex.get("start_line"), ex.get("end_line")
    if not (type(s) is int and type(e) is int and 1 <= s <= e <= len(lines)):
        raise ValueError("invalid line range")
    span = "\n".join(lines[s-1:e])
    if not span.strip() or ex.get("text") != span:
        raise ValueError("text must equal the complete nonempty line span")
    return {**{k: entry[k] for k in ("document_id", "original_path", "title", "category", "content_hash")},
            "current_path": path.as_posix(), "start_line": s, "end_line": e,
            "text": span, "excerpt_id": f"{entry['document_id']}:{s}-{e}"}


mcp = FastMCP("es-excerpts")


@mcp.tool()
def upsert_excerpts(excerpts: list[dict]) -> dict:
    if not _ensure_index():
        return {"ok": False, "error": "Elasticsearch unreachable"}

    now = dt.datetime.now(dt.timezone.utc).isoformat()
    ok = 0
    rejected = []
    indexed_excerpt_ids = []

    canonical_ids = []
    for ex in excerpts:
        submitted_id = ex.get("excerpt_id")
        try:
            if not isinstance(submitted_id, str) or not submitted_id.strip():
                raise ValueError("missing excerpt_id")
            body = _validated_body(ex)
            body["indexed_at"] = now
            ES.index(index=INDEX, id=body["excerpt_id"], document=body, refresh=True)
            ok += 1
            indexed_excerpt_ids.append(submitted_id)
            canonical_ids.append(body["excerpt_id"])
        except Exception as e:
            rejected.append({"id": submitted_id, "reason": str(e)})
    return {"ok": not rejected, "inserted_or_updated": ok,
            "indexed_excerpt_ids": indexed_excerpt_ids,
            "canonical_excerpt_ids": canonical_ids,
            "rejected": rejected, "rejected_count": len(rejected)}


@mcp.tool()
def search_excerpts(query: str = "", size: int = 5, excerpt_id: str = "", document_id: str = "") -> dict:
    if not _ensure_index():
        return {"ok": False, "error": "Elasticsearch unreachable"}
    try:
        if not 1 <= size <= 20:
            raise ValueError("size must be between 1 and 20")
        filters = [{"term": {k: v}} for k, v in (("excerpt_id", excerpt_id), ("document_id", document_id)) if v]
        must = [{"multi_match": {"query": query, "fields": ["text^2", "title", "category"]}}] if query else []
        resp = ES.search(index=INDEX, size=size, query={"bool": {"filter": filters, "must": must}})
        return {"ok": True, "hits": [{**h["_source"], "score": h["_score"]} for h in resp["hits"]["hits"]]}
    except Exception as e:
        return {"ok": False, "error": f"search failed: {e}"}


@mcp.tool()
def update_path(document_id: str, new_path: str) -> dict:
    if not _ensure_index():
        return {"ok": False, "error": "Elasticsearch unreachable"}

    try:
        path, entry, _ = _document(document_id, new_path, require_catalog_path=False)
        category = path.parts[1]
        old = WORKSPACE / entry["current_path"]
        if old.resolve() != (WORKSPACE / path).resolve() and old.exists():
            raise ValueError("previous catalog source still exists")

        resp = ES.update_by_query(
            index=INDEX,
            query={"term": {"document_id": document_id}},
            script={
                "source": """
                    ctx._source.current_path = params.p;
                    ctx._source.category = params.c;
                """,
                "params": {
                    "p": path.as_posix(),
                    "c": category
                }
            },
            refresh=True,
        )

        if resp.get("failures") or resp.get("version_conflicts") or resp.get("timed_out"):
            return {"ok": False, "error": "incomplete path update", "updated": resp.get("updated", 0)}
        return {
            "ok": True,
            "updated": resp.get("updated", 0),
            "document_id": document_id,
            "new_path": path.as_posix(),
            "new_category": category
        }

    except Exception as e:
        return {"ok": False, "error": f"update_path failed: {e}"}



@mcp.tool()
def count_excerpts(document_id: str = "") -> dict:
    if not _ensure_index():
        return {"ok": False, "error": "Elasticsearch unreachable"}
    try:
        q = {"term": {"document_id": document_id}} if document_id else {"match_all": {}}
        return {"ok": True, "count": ES.count(index=INDEX, query=q)["count"]}
    except Exception as e:
        return {"ok": False, "error": f"count failed: {e}"}


if os.getenv("LAB03_ENABLE_INDEXING") == "1":
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
    _embedder = None

    @mcp.tool()
    def index_hierarchy(document_id: str, description: str, summary: str) -> dict:
        """Index all source fragments of a catalog document and its agent-written summary."""
        global _embedder
        try:
            from hierarchical_retrieval.indexer import index_document
            from hierarchical_retrieval.embeddings import IsolatedEmbedder
            if _embedder is None:
                _embedder = IsolatedEmbedder()
            return index_document(WORKSPACE, ES, _embedder, document_id, description, summary)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    @mcp.tool()
    def embedding_probe() -> dict:
        """Test isolated inference without writing any corpus records."""
        from hierarchical_retrieval.embeddings import IsolatedEmbedder
        import math
        try:
            v = IsolatedEmbedder().encode(['Agent delegation and persistent checkpoints'])[0]
            return {'ok': len(v) == 384 and all(math.isfinite(x) for x in v) and abs(sum(x*x for x in v)-1) < 0.001, 'dimensions': len(v)}
        except Exception as exc:
            return {'ok': False, 'error': str(exc)}


if os.getenv("LAB03_ENABLE_SEARCH") == "1":
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
    from hierarchical_retrieval.retrieval import Retrieval
    retrieval = Retrieval(WORKSPACE, ES)

    @mcp.tool()
    def corpus_list(folder: str = "", offset: int = 0, size: int = 5) -> dict:
        """List L0 documents and folder paths; follow next_offset until null."""
        try:
            return retrieval.l0(folder, offset, size)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    @mcp.tool()
    def document_structure(document_id: str, offset: int = 0, size: int = 5) -> dict:
        """Read L1 metadata and paginated section pointers."""
        try:
            return retrieval.l1(document_id, offset, size)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    @mcp.tool()
    def list_fragments(document_id: str, section_id: str = "", offset: int = 0, size: int = 5) -> dict:
        """Read all L2 parts of document or section by pages."""
        try:
            return retrieval.fragments(document_id, section_id, offset, size)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    @mcp.tool()
    def read_fragment(fragment_id: str) -> dict:
        """Read original L2 fragment and neighbor IDs."""
        try:
            return retrieval.fragment(fragment_id)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    @mcp.tool()
    def read_source_range(document_id: str, start_line: int = 1, end_line: int = 12) -> dict:
        """Read original source line range by document ID."""
        try:
            return retrieval.read_range(document_id, start_line, end_line)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    @mcp.tool()
    def read_source_page(document_id: str, page_number: int, offset: int = 0, size: int = 5) -> dict:
        """Read source page fragments with pagination."""
        try:
            return retrieval.read_range(document_id, offset+1, offset+size, page_number)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    @mcp.tool()
    def search_fulltext(level: str, query: str, folder: str = "", document_id: str = "", offset: int = 0, size: int = 5) -> dict:
        """Complete Elasticsearch full-text matches in stable order, L1 or L2."""
        try:
            return retrieval.fulltext(level, query, folder, document_id, offset, size)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    @mcp.tool()
    def search_grep(level: str, query: str, folder: str = "", document_id: str = "", offset: int = 0, size: int = 5) -> dict:
        """Case-sensitive literal substring search with matching lines; paginate all results."""
        try:
            return retrieval.grep(level, query, folder, document_id, offset, size)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    @mcp.tool()
    def search_vector(level: str, query: str, folder: str = "", document_id: str = "", size: int = 5) -> dict:
        """Ranked semantic retrieval, L1 or L2; not for exhaustive traversal."""
        try:
            return retrieval.vector(level, query, folder, document_id, size)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

if __name__ == "__main__":
    _ensure_index()
    mcp.run(transport="stdio")