# Eight typed tools + two skill tools
import os
import pathlib
import shutil
import re
import uuid
import hashlib
import json
from urllib.parse import urlsplit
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
    if p.startswith("/") or pathlib.PureWindowsPath(p).drive:
        raise ValueError("absolute paths are forbidden")
    parts = pathlib.PurePosixPath(p).parts
    if ".." in parts:
        raise PermissionError("parent-directory traversal is forbidden")
    if parts and parts[0].lower() == "workspace":
        raise ValueError("use workspace-relative paths without workspace/ prefix")
    return pathlib.PurePosixPath(p).as_posix()


def _safe(path: str) -> pathlib.Path:
    p = (WORKSPACE / _normalize(path)).resolve()
    p.relative_to(WORKSPACE)
    return p


def _children(base, recursive):
    # Do not follow symlink directories or inspect external link targets.
    for child in sorted(base.iterdir(), key=lambda p: p.name):
        if child.is_symlink():
            continue
        child = _safe(child.relative_to(WORKSPACE).as_posix())
        yield child
        if recursive and child.is_dir():
            yield from _children(child, True)


def _bounded_lines(lines):
    out, remaining = [], MAX_OUTPUT_CHARS // 2
    for line in lines:
        if remaining <= 0:
            return out, True
        if len(line) + 1 > remaining:
            out.append(line[:max(0, remaining - 1)])
            return out, True
        out.append(line)
        remaining -= len(line) + 1
    return out, False


def _validation_error(error):
    return json.dumps({"ok": False, "error": "invalid tool arguments"})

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
        if not isinstance(n, int) or isinstance(n, bool) or n <= 0:
            raise ValueError("n must be a positive integer")
        p = _safe(path)
        if not p.is_file():
            raise ValueError(f"not a file: {path}")
        with p.open(encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
        sel, trunc = _bounded_lines(lines[:n])
        return {"ok": True, "path": _rel(p), "n": n, "lines": sel,
                "text": "\n".join(sel), "truncated": trunc}
    except Exception as e:
        return {"ok": False, "error": str(e)}

def tail_tool(path: str, n: int) -> dict:
    try:
        if not isinstance(n, int) or isinstance(n, bool) or n <= 0:
            raise ValueError("n must be a positive integer")
        p = _safe(path)
        if not p.is_file():
            raise ValueError(f"not a file: {path}")
        with p.open(encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
        sel, trunc = _bounded_lines(lines[-n:] if n <= len(lines) else lines[:])
        return {"ok": True, "path": _rel(p), "n": n, "lines": sel,
                "text": "\n".join(sel), "truncated": trunc}
    except Exception as e:
        return {"ok": False, "error": str(e)}

class GrepArgs(BaseModel):
    pattern: str
    path: str
    recursive: bool = True
    max_matches: int = Field(50, gt=0, le=500)


def grep_tool(pattern: str, path: str, recursive: bool = True, max_matches: int = 50) -> dict:
    try:
        if not 1 <= max_matches <= 500:
            raise ValueError("max_matches must be between 1 and 500")
        base = _safe(path)
        if not base.exists():
            raise ValueError(f"missing: {path}")
        files = [base] if base.is_file() else _children(base, recursive)
        matches, used = [], 0
        for f in files:
            if not f.is_file():
                continue
            with f.open(encoding="utf-8", errors="replace") as stream:
                for i, line in enumerate(stream, 1):
                    line = line.rstrip("\r\n")
                    if pattern not in line:
                        continue
                    item = {"path": _rel(f), "line": i, "text": line}
                    cost = len(json.dumps(item, ensure_ascii=False)) + 2
                    if len(matches) >= max_matches or used + cost > MAX_OUTPUT_CHARS:
                        return {"ok": True, "pattern": pattern[:500], "matches": matches, "truncated": True}
                    matches.append(item)
                    used += cost
        return {"ok": True, "pattern": pattern[:500], "matches": matches, "truncated": False}
    except Exception as e:
        return {"ok": False, "error": str(e)}

class LsArgs(BaseModel):
    path: str = Field(".", description="workspace-relative directory path")
    recursive: bool = Field(False, description="If true, walk all descendants; default one level.")


def ls_tool(path: str = ".", recursive: bool = False) -> dict:
    try:
        p = _safe(path)
        if not p.is_dir():
            raise ValueError(f"not a directory: {path}")
        entries, used, truncated = [], 0, False
        for child in _children(p, recursive):
            if not (child.is_file() or child.is_dir()):
                continue
            item = {"path" if recursive else "name": _rel(child) if recursive else child.name,
                    "type": "dir" if child.is_dir() else "file",
                    "size": None if child.is_dir() else child.stat().st_size}
            cost = len(json.dumps(item, ensure_ascii=False)) + 2
            if used + cost > MAX_OUTPUT_CHARS:
                truncated = True
                break
            entries.append(item)
            used += cost
        return {"ok": True, "path": _rel(p), "recursive": recursive,
                "entries": entries, "truncated": truncated}
    except Exception as e:
        return {"ok": False, "error": str(e)}

class WriteArgs(BaseModel):
    path: str
    content: str
    mode: str = Field("overwrite", pattern="^(overwrite|append)$")



def write_tool(path: str, content: str, mode: str = "overwrite") -> dict:
    try:
        if mode not in ("overwrite", "append"):
            raise ValueError("mode must be overwrite or append")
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
        source_parts = src.relative_to(WORKSPACE).parts
        destination_parts = dst.relative_to(WORKSPACE).parts

        if len(source_parts) < 2 or source_parts[0] not in ("input", "data"):
            raise ValueError("source must be a document inside input/ or data/")

        if len(destination_parts) < 2 or destination_parts[0] != "data":
            raise ValueError("destination must be inside data/")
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
        catalog_path = _safe("catalog.json")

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
        if urlsplit(url).scheme not in ("http", "https"):
            raise ValueError("only HTTP and HTTPS URLs are allowed")
        with httpx.Client(timeout=5.0, follow_redirects=True, max_redirects=5) as c:
            with c.stream("GET", url) as r:
                body = bytearray()
                truncated = False
                for chunk in r.iter_bytes(chunk_size=8192):
                    remaining = MAX_WEB_BYTES - len(body)
                    body.extend(chunk[:remaining])
                    if len(chunk) > remaining:
                        truncated = True
                        break
                text = body.decode(r.encoding or "utf-8", errors="replace")
                text, text_truncated = _truncate(text)
                result = {"ok": r.is_success, "original_url": url, "final_url": str(r.url),
                          "status": r.status_code, "text": text,
                          "truncated": truncated or text_truncated}
                if not r.is_success:
                    result["error"] = f"HTTP {r.status_code}"
                return result
    except httpx.TimeoutException:
        return {"ok": False, "original_url": url, "error": "timeout"}
    except Exception as e:
        return {"ok": False, "original_url": url, "error": str(e)}

file_tools = [
    StructuredTool.from_function(handle_validation_error=_validation_error, func=cat_tool,   name="cat",  description="Read a text file from workspace.", args_schema=CatArgs),
    StructuredTool.from_function(handle_validation_error=_validation_error, func=head_tool,  name="head", description="First n lines of a file.", args_schema=HeadTailArgs),
    StructuredTool.from_function(handle_validation_error=_validation_error, func=tail_tool,  name="tail", description="Last n lines of a file.", args_schema=HeadTailArgs),
    StructuredTool.from_function(handle_validation_error=_validation_error, func=grep_tool,  name="grep", description="Literal substring search.", args_schema=GrepArgs),
    StructuredTool.from_function(handle_validation_error=_validation_error, func=ls_tool,    name="ls",   description="List a directory. Set recursive=True to walk descendants.", args_schema=LsArgs),
    StructuredTool.from_function(handle_validation_error=_validation_error, func=write_tool, name="write",description="Write UTF-8 text to a file (creates parents). Mode 'overwrite' or 'append'.", args_schema=WriteArgs),
    StructuredTool.from_function(handle_validation_error=_validation_error, func=move_tool, name="move", description=("Move a file without overwriting. Returns document_id and content_hash. For organization tasks, also provide classification_confidence (high, medium, or low) and classification_reason based on inspected content."), args_schema=MoveArgs,),
    StructuredTool.from_function(handle_validation_error=_validation_error, func=web_fetch_tool, name="web_fetch", description="Fetch a known text/HTML URL.", args_schema=WebFetchArgs),
]


def list_skills() -> dict:
    try:
        out = []
        root = _safe("skills")
        for folder in _children(root, False):
            if not folder.is_dir():
                continue
            p = folder / "SKILL.md"
            if p.is_symlink() or not p.is_file():
                continue
            p = _safe(p.relative_to(WORKSPACE).as_posix())
            with p.open(encoding="utf-8") as f:
                txt = f.read(MAX_OUTPUT_CHARS + 1)
            m = re.match(
                r"---\nname: (.+?)\ndescription: (.+?)\n---",
                txt.lstrip("\ufeff \t\r\n"),
                re.S,
            )
            if m:
                out.append({"name": m.group(1), "description": m.group(2), "path": _rel(p)})
        return {"ok": True, "skills": out}
    except Exception as e:
        return {"ok": False, "error": str(e)}

class LoadSkillArgs(BaseModel):
    name: str = Field(..., description="skill directory name, e.g. 'organize-files'")


def load_skill(name: str) -> dict:
    try:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
            raise ValueError("invalid skill directory name")
        root = _safe("skills")
        p = root / name / "SKILL.md"
        if p.parent.is_symlink() or p.is_symlink():
            raise PermissionError("symbolic link skills are forbidden")
        p = _safe(p.relative_to(WORKSPACE).as_posix())
        p.relative_to(root)
        if not p.is_file():
            raise ValueError(f"unknown skill: {name}")
        with p.open(encoding="utf-8") as f:
            content = f.read(MAX_OUTPUT_CHARS + 1)
        if len(content) > MAX_OUTPUT_CHARS:
            raise ValueError("skill exceeds output limit")
        return {"ok": True, "name": name, "content": content}
    except Exception as e:
        return {"ok": False, "error": str(e)}

skill_tools = [
    StructuredTool.from_function(handle_validation_error=_validation_error, func=
        list_skills, name="list_skills",
        description="List skill name+description metadata. Call this first to see which skills exist.",
    ),
    StructuredTool.from_function(handle_validation_error=_validation_error, func=
        load_skill, name="load_skill",
        description="Load the full SKILL.md procedure for a named skill.",
        args_schema=LoadSkillArgs,
    ),
]