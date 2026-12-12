# Eight typed tools + two skill tools
import os
import pathlib
import shutil
import re
import uuid
import hashlib
import json
import httpx
from pydantic import BaseModel, Field
from typing import Literal
from langchain_core.tools import StructuredTool

MAX_OUTPUT_CHARS = 8000
MAX_WEB_BYTES    = 200_000

WORKSPACE = pathlib.Path(os.getenv("WORKSPACE", "./workspace")).resolve()
SKILLS_DIR = WORKSPACE / "skills"


def _normalize(path: str) -> str:
    p = str(path).strip().replace("\\", "/")
    while p.startswith("./"):
        p = p[2:]
    p = p.lstrip("/")
    pl = p.lower()
    if pl == "workspace" or pl.startswith("workspace/"):
        raise ValueError(
            "paths are workspace-relative: use 'input/foo.md', not 'workspace/input/foo.md'"
        )
    while "//" in p:
        p = p.replace("//", "/")
    return p.rstrip("/") or "."


def _safe(path: str) -> pathlib.Path:
    norm = _normalize(path).replace("\\", "/")
    candidate = pathlib.Path(norm)

    p = (
        candidate.resolve()
        if candidate.is_absolute()
        else (WORKSPACE / candidate).resolve()
    )

    try:
        rel = p.relative_to(WORKSPACE)
    except ValueError:
        print("[PATH DEBUG]")
        print("Original path:", repr(path))
        print("Normalized path:", repr(norm))
        print("WORKSPACE:", repr(str(WORKSPACE)))
        print("CWD:", repr(str(pathlib.Path.cwd())))
        print("Resolved path:", repr(str(p)))
        raise PermissionError(f"path escapes workspace: {path}")

    if rel.parts and rel.parts[0].lower() == "workspace":
        raise PermissionError(
            f"paths are workspace-relative; do not prefix with 'workspace/': {path}"
        )

    return p


def _rel(p: pathlib.Path) -> str:
    try:
        return str(p.resolve().relative_to(WORKSPACE))
    except ValueError:
        return str(p)


def _truncate(text: str):
    if len(text) <= MAX_OUTPUT_CHARS:
        return text, False
    return text[:MAX_OUTPUT_CHARS], True


class CatArgs(BaseModel):
    path: str = Field(..., description="workspace-relative file path, e.g. 'input/foo.md'")


def cat_tool(path: str) -> dict:
    try:
        p = _safe(path)
        if p.is_dir():
            return {"ok": False, "error": f"'{_rel(p)}' is a directory; use ls"}
        if not p.is_file():
            return {"ok": False, "error": f"not a file: {path}"}
        text = p.read_text(encoding="utf-8", errors="replace")
        text, trunc = _truncate(text)
        return {"ok": True, "path": _rel(p), "text": text, "truncated": trunc}
    except Exception as e:
        return {"ok": False, "error": str(e)}


class HeadTailArgs(BaseModel):
    path: str
    n: int = Field(..., gt=0, description="positive number of lines")


def head_tool(path: str, n: int) -> dict:
    try:
        p = _safe(path)
        if not p.is_file():
            return {"ok": False, "error": f"not a file: {path}"}
        lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
        sel = lines[:n]
        text, trunc = _truncate("\n".join(sel))
        return {"ok": True, "path": _rel(p), "n": n, "lines": sel, "text": text, "truncated": trunc}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def tail_tool(path: str, n: int) -> dict:
    try:
        p = _safe(path)
        if not p.is_file():
            return {"ok": False, "error": f"not a file: {path}"}
        lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
        sel = lines[-n:] if n <= len(lines) else lines[:]
        text, trunc = _truncate("\n".join(sel))
        return {"ok": True, "path": _rel(p), "n": n, "lines": sel, "text": text, "truncated": trunc}
    except Exception as e:
        return {"ok": False, "error": str(e)}


class GrepArgs(BaseModel):
    pattern: str
    path: str
    recursive: bool = True
    max_matches: int = Field(50, gt=0, le=500)


def grep_tool(pattern: str, path: str, recursive: bool = True, max_matches: int = 50) -> dict:
    try:
        base = _safe(path)
        if not base.exists():
            return {"ok": False, "error": f"missing: {path}"}
        files = [base] if base.is_file() else (
            sorted([f for f in base.rglob("*") if f.is_file()]) if recursive
            else sorted([f for f in base.iterdir() if f.is_file()])
        )
        matches, truncated = [], False
        for f in files:
            try:
                lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
            except Exception:
                continue
            for i, line in enumerate(lines, start=1):
                if pattern in line:
                    if len(matches) >= max_matches:
                        truncated = True
                        break
                    matches.append({"path": _rel(f), "line": i, "text": line})
            if truncated:
                break
        return {"ok": True, "pattern": pattern, "matches": matches, "truncated": truncated}
    except Exception as e:
        return {"ok": False, "error": str(e)}


class LsArgs(BaseModel):
    path: str = Field(".", description="workspace-relative directory path")
    recursive: bool = Field(False, description="If true, walk all descendants; default one level.")


def ls_tool(path: str = ".", recursive: bool = False) -> dict:
    try:
        p = _safe(path)
        if not p.is_dir():
            return {"ok": False, "error": f"not a directory: {path}"}
        if recursive:
            entries = []
            for child in sorted(p.rglob("*")):
                if child.is_file():
                    entries.append({"path": _rel(child), "type": "file", "size": child.stat().st_size})
                else:
                    entries.append({"path": _rel(child), "type": "dir", "size": None})
            return {"ok": True, "path": _rel(p), "recursive": True, "entries": entries}
        entries = []
        for child in sorted(p.iterdir(), key=lambda x: (x.is_file(), x.name)):
            if child.is_dir():
                entries.append({"name": child.name, "type": "dir", "size": None})
            else:
                entries.append({"name": child.name, "type": "file", "size": child.stat().st_size})
        return {"ok": True, "path": _rel(p), "recursive": False, "entries": entries}
    except Exception as e:
        return {"ok": False, "error": str(e)}


class WriteArgs(BaseModel):
    path: str
    content: str
    mode: str = Field("overwrite", pattern="^(overwrite|append)$")



def write_tool(path: str, content: str, mode: str = "overwrite") -> dict:
    try:
        p = _safe(path)

        catalog_path = (WORKSPACE / "catalog.json").resolve()
        if p.resolve() == catalog_path:
            return {
                "ok": False,
                "error": (
                    "catalog.json is managed exclusively by the application. "
                    "Use the move tool for document organization; do not write "
                    "or modify the catalog directly."
                ),
            }

        if p.is_dir():
            return {
                "ok": False,
                "error": f"'{_rel(p)}' is a directory; give a file path"
            }

        p.parent.mkdir(parents=True, exist_ok=True)

        with p.open("w" if mode == "overwrite" else "a", encoding="utf-8") as f:
            f.write(content)

        return {
            "ok": True,
            "path": _rel(p),
            "mode": mode,
            "bytes": len(content.encode())
        }

    except Exception as e:
        return {"ok": False, "error": str(e)}



class MoveArgs(BaseModel):
    source: str = Field(
        ...,
        description="Source path, e.g. 'input/file.txt'"
    )
    destination: str = Field(
        ...,
        description="Destination path, e.g. 'data/lectures/file.txt'"
    )
    classification_confidence: Literal["high", "medium", "low"] | None = Field(
        default=None,
        description=(
            "Confidence in the category classification. "
            "Use high, medium, or low. Required for file organization."
        )
    )
    classification_reason: str = Field(
        default="",
        max_length=500,
        description=(
            "Brief explanation based on the inspected document content. "
            "Required for file organization."
        )
    )



def move_tool(
    source: str,
    destination: str,
    classification_confidence: str | None = None,
    classification_reason: str = "",
) -> dict:
    try:
        src = _safe(source)
        dst = _safe(destination)

        if not src.is_file():
            return {"ok": False, "error": f"source not a file: {source}"}

        if dst.exists():
            return {
                "ok": False,
                "error": f"destination exists (conflict): {destination}"
            }

        data = src.read_bytes()
        content_hash = hashlib.sha256(data).hexdigest()

        source_rel = _rel(src).replace("\\", "/")
        catalog_path = WORKSPACE / "catalog.json"

        # Reuse the existing document ID if this file is already catalogued.
        existing_record = None

        if catalog_path.exists():
            try:
                catalog = json.loads(catalog_path.read_text(encoding="utf-8-sig"))
            except (json.JSONDecodeError, OSError):
                return {
                    "ok": False,
                    "error": "Cannot safely move: catalog.json is invalid or unreadable."
                }

            if not isinstance(catalog, list):
                return {
                    "ok": False,
                    "error": "Cannot safely move: catalog.json must contain a JSON list."
                }

            existing_record = next(
                (
                    item for item in catalog
                    if item.get("current_path", "").replace("\\", "/") == source_rel
                ),
                None,
            )

        if existing_record:
            document_id = existing_record["document_id"]
            existing_document = True
        else:
            document_id = str(uuid.uuid4())
            existing_document = False

        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))

        return {
            "ok": True,
            "source": source_rel,
            "destination": _rel(dst).replace("\\", "/"),
            "document_id": document_id,
            "content_hash": content_hash,
            "bytes": len(data),
            "existing_document": existing_document,
            "classification_confidence": classification_confidence,
            "classification_reason": classification_reason.strip(),
        }

    except Exception as e:
        return {"ok": False, "error": str(e)}


class WebFetchArgs(BaseModel):
    url: str


def web_fetch_tool(url: str) -> dict:
    try:
        with httpx.Client(timeout=5.0, follow_redirects=True) as c:
            r = c.get(url)
            text = r.text[:MAX_WEB_BYTES]
            return {"ok": r.is_success, "original_url": url, "final_url": str(r.url),
                    "status": r.status_code, "text": text,
                    "truncated": len(r.text) > MAX_WEB_BYTES}
    except httpx.TimeoutException:
        return {"ok": False, "original_url": url, "error": "timeout"}
    except Exception as e:
        return {"ok": False, "original_url": url, "error": str(e)}


file_tools = [
    StructuredTool.from_function(cat_tool,   name="cat",  description="Read a text file from workspace.", args_schema=CatArgs),
    StructuredTool.from_function(head_tool,  name="head", description="First n lines of a file.", args_schema=HeadTailArgs),
    StructuredTool.from_function(tail_tool,  name="tail", description="Last n lines of a file.", args_schema=HeadTailArgs),
    StructuredTool.from_function(grep_tool,  name="grep", description="Literal substring search.", args_schema=GrepArgs),
    StructuredTool.from_function(ls_tool,    name="ls",   description="List a directory. Set recursive=True to walk descendants.", args_schema=LsArgs),
    StructuredTool.from_function(write_tool, name="write",description="Write UTF-8 text to a file (creates parents). Mode 'overwrite' or 'append'.", args_schema=WriteArgs),
    StructuredTool.from_function(move_tool, name="move", description=("Move a file without overwriting. Returns document_id and content_hash. For organization tasks, also provide classification_confidence (high, medium, or low) and classification_reason based on inspected content."), args_schema=MoveArgs,),
    StructuredTool.from_function(web_fetch_tool, name="web_fetch", description="Fetch a known text/HTML URL.", args_schema=WebFetchArgs),
]


def list_skills() -> dict:
    out = []
    for p in sorted(SKILLS_DIR.glob("*/SKILL.md")):
        txt = p.read_text(encoding="utf-8")
        m = re.match(r"---\nname: (.+?)\ndescription: (.+?)\n---", txt, re.S)
        if m:
            out.append({"name": m.group(1), "description": m.group(2), "path": _rel(p)})
        else:
            out.append({"path": _rel(p)})
    return {"ok": True, "skills": out}


class LoadSkillArgs(BaseModel):
    name: str = Field(..., description="skill directory name, e.g. 'organize-files'")


def load_skill(name: str) -> dict:
    p = SKILLS_DIR / name / "SKILL.md"
    if not p.is_file():
        return {"ok": False, "error": f"unknown skill: {name}"}
    return {"ok": True, "name": name, "content": p.read_text(encoding="utf-8")}


skill_tools = [
    StructuredTool.from_function(
        list_skills, name="list_skills",
        description="List skill name+description metadata. Call this first to see which skills exist.",
    ),
    StructuredTool.from_function(
        load_skill, name="load_skill",
        description="Load the full SKILL.md procedure for a named skill.",
        args_schema=LoadSkillArgs,
    ),
]