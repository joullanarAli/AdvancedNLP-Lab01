import os, pathlib, hashlib, datetime as dt
from mcp.server.fastmcp import FastMCP
from elasticsearch import Elasticsearch

INDEX = os.getenv("ELASTIC_INDEX", "lab01_excerpts")
WORKSPACE = pathlib.Path(os.getenv("WORKSPACE", "./workspace")).resolve()
ES = Elasticsearch(os.getenv("ELASTIC_URL", "http://localhost:9200"), verify_certs=False)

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
        print(f"[mcp_es_server] WARNING: Elasticsearch unreachable: {e}", flush=True)
        return False


def _verify_excerpt(ex: dict):
    p = (WORKSPACE / ex["current_path"]).resolve()
    try:
        p.relative_to(WORKSPACE)
    except ValueError:
        return False, f"path escapes workspace: {ex['current_path']}"
    if not p.is_file():
        return False, f"file missing: {ex['current_path']}"
    data = p.read_bytes()
    if hashlib.sha256(data).hexdigest() != ex.get("content_hash", ""):
        return False, f"content_hash mismatch for {ex['current_path']}"
    lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
    s, e = ex.get("start_line"), ex.get("end_line")
    if not (isinstance(s, int) and isinstance(e, int) and 1 <= s <= e <= len(lines)):
        return False, f"invalid line range {s}-{e} for {ex['current_path']}"
    source_span = "\n".join(lines[s-1:e])
    if ex.get("text", "").strip() not in source_span:
        return False, f"text not found at lines {s}-{e} of {ex['current_path']}"
    return True, ""


mcp = FastMCP("es-excerpts")


@mcp.tool()
def upsert_excerpts(excerpts: list[dict]) -> dict:
    if not _ensure_index():
        return {"ok": False, "error": "Elasticsearch unreachable"}

    now = dt.datetime.now(dt.timezone.utc).isoformat()
    ok = 0
    rejected = []
    indexed_excerpt_ids = []

    for ex in excerpts:
        if not ex.get("excerpt_id"):
            rejected.append({
                "id": None,
                "reason": "missing excerpt_id"
            })
            continue

        valid, reason = _verify_excerpt(ex)
        if not valid:
            rejected.append({
                "id": ex["excerpt_id"],
                "reason": reason
            })
            continue

        body = {**ex, "indexed_at": now}

        try:
            ES.index(
                index=INDEX,
                id=ex["excerpt_id"],
                document=body,
                refresh=True,
            )
            ok += 1
            indexed_excerpt_ids.append(ex["excerpt_id"])

        except Exception as e:
            rejected.append({
                "id": ex["excerpt_id"],
                "reason": f"index error: {e}"
            })

    return {
        "ok": True,
        "inserted_or_updated": ok,
        "indexed_excerpt_ids": indexed_excerpt_ids,
        "rejected": rejected,
        "rejected_count": len(rejected),
    }


@mcp.tool()
def search_excerpts(query: str, size: int = 5) -> dict:
    if not _ensure_index():
        return {"ok": False, "error": "Elasticsearch unreachable"}
    try:
        resp = ES.search(index=INDEX, size=size,
                         query={"multi_match": {"query": query,
                                                "fields": ["text^2", "title", "category"]}})
        return {"ok": True, "hits": [{**h["_source"], "score": h["_score"]} for h in resp["hits"]["hits"]]}
    except Exception as e:
        return {"ok": False, "error": f"search failed: {e}"}


@mcp.tool()
def update_path(document_id: str, new_path: str) -> dict:
    if not _ensure_index():
        return {"ok": False, "error": "Elasticsearch unreachable"}

    try:
        # Normalize and validate the destination path.
        path = pathlib.PurePosixPath(new_path.replace("\\", "/"))

        if path.is_absolute() or ".." in path.parts:
            return {"ok": False, "error": "Invalid destination path"}

        # The category is the first directory under data/.
        if len(path.parts) < 3 or path.parts[0] != "data":
            return {
                "ok": False,
                "error": "Expected a path like data/<category>/<filename>"
            }

        category = path.parts[1]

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


if __name__ == "__main__":
    _ensure_index()
    mcp.run(transport="stdio")