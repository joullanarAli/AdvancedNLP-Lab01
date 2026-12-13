
import os
import sys
import json
import hashlib
import pathlib
import tempfile
from uuid import uuid4

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _run_checks():
    with tempfile.TemporaryDirectory() as tmp:
        workspace = pathlib.Path(tmp)

        os.environ["WORKSPACE"] = str(workspace)
        os.environ["ELASTIC_INDEX"] = (
            f"lab01_excerpts_test_{uuid4().hex[:8]}"
        )

        from workspace.mcp_es_server import (
            ES,
            INDEX,
            upsert_excerpts,
            search_excerpts,
            count_excerpts,
            update_path,
        )

        assert INDEX == os.environ["ELASTIC_INDEX"]
        assert INDEX.startswith("lab01_excerpts_test_")

        old_path = "data/courses/test_document.md"
        new_path = "data/projects/test_document.md"

        source = workspace / old_path
        destination = workspace / new_path

        source.parent.mkdir(parents=True)
        destination.parent.mkdir(parents=True, exist_ok=True)

        text = "Neural networks\nTest document"
        source.write_bytes(text.encode("utf-8"))

        document_id = str(uuid4())
        content_hash = hashlib.sha256(
            source.read_bytes()
        ).hexdigest()

        document = {
            "document_id": document_id,
            "original_path": "input/test_document.md",
            "current_path": old_path,
            "title": "Test Document",
            "category": "courses",
            "content_hash": content_hash,
            "classification_confidence": "high",
            "classification_reason": "Test fixture",
            "indexing_status": "not_indexed",
            "note": "",
        }

        catalog_path = workspace / "catalog.json"

        def save_catalog():
            catalog_path.write_text(
                json.dumps([document], indent=2),
                encoding="utf-8",
            )

        save_catalog()

        excerpt = {
            **document,
            "excerpt_id": "test-excerpt",
            "text": text,
            "start_line": 1,
            "end_line": 2,
        }

        canonical_id = f"{document_id}:1-2"

        passed = 0

        def check(name, condition):
            nonlocal passed
            assert condition, f"[FAIL] {name}"
            passed += 1
            print(f"[PASS] {name}")

        try:
            # 1. Index the original document.
            result = upsert_excerpts([excerpt])
            print("Initial upsert:", result)

            check(
                "Initial excerpt indexed",
                result.get("ok")
                and result.get("inserted_or_updated") == 1,
            )

            # 2. Reject a destination that does not exist.
            result = update_path(document_id, new_path)

            check(
                "Missing destination rejected",
                result.get("ok") is False,
            )

            # 3. Reject path traversal.
            result = update_path(
                document_id, "../outside.md"
            )

            check(
                "Path traversal rejected",
                result.get("ok") is False,
            )

            # 4. Reject unknown document identity.
            result = update_path(str(uuid4()), old_path)

            check(
                "Unknown document ID rejected",
                result.get("ok") is False,
            )

            # 5. Reject a copy when the old source still exists.
            destination.write_bytes(source.read_bytes())

            result = update_path(document_id, new_path)

            check(
                "Copy mistaken for move rejected",
                result.get("ok") is False,
            )

            destination.unlink()

            # 6. Perform a real filesystem move.
            source.rename(destination)

            check(
                "Physical file moved",
                not source.exists() and destination.exists(),
            )

            # 7. Synchronize Elasticsearch.
            result = update_path(document_id, new_path)
            print("Path synchronization:", result)

            check(
                "Elasticsearch path synchronized",
                result.get("ok")
                and result.get("updated") == 1,
            )

            # 8. Verify stored excerpt.
            result = search_excerpts(
                excerpt_id=canonical_id
            )

            hits = result.get("hits", [])

            check(
                "Excerpt remains searchable",
                result.get("ok") and len(hits) == 1,
            )

            hit = hits[0]

            check(
                "Current path updated",
                hit["current_path"] == new_path,
            )

            check(
                "Category updated",
                hit["category"] == "projects",
            )

            check(
                "Document ID preserved",
                hit["document_id"] == document_id,
            )

            check(
                "Excerpt ID preserved",
                hit["excerpt_id"] == canonical_id,
            )

            check(
                "Content hash preserved",
                hit["content_hash"] == content_hash,
            )

            check(
                "Excerpt text preserved",
                hit["text"] == text,
            )

            check(
                "Original path preserved",
                hit["original_path"] == document["original_path"],
            )

            # 9. Update the isolated catalog.
            document["current_path"] = new_path
            document["category"] = "projects"
            document["indexing_status"] = "indexed"
            save_catalog()

            # 10. Repeat synchronization.
            result = update_path(document_id, new_path)

            check(
                "Repeated synchronization succeeds",
                result.get("ok"),
            )

            # 11. Verify no duplicate records.
            result = count_excerpts(document_id)

            check(
                "Excerpt count unchanged",
                result.get("ok")
                and result.get("count") == 1,
            )

            print("\n========== TEST SUMMARY ==========")
            print(f"Passed: {passed}")
            print("Failed: 0")

        finally:
            if INDEX.startswith("lab01_excerpts_test_"):
                ES.indices.delete(
                    index=INDEX,
                    ignore_unavailable=True,
                )
                print(f"Temporary index deleted: {INDEX}")


def test():
    # Isolate environment and import-time MCP configuration in a fresh process.
    import subprocess
    result = subprocess.run([sys.executable, str(pathlib.Path(__file__).resolve())], cwd=ROOT, timeout=180)
    assert result.returncode == 0, f"MCP verification subprocess failed: {result.returncode}"


if __name__ == "__main__":
    _run_checks()
