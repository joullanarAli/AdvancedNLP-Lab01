
import os
import sys
import json
import pathlib
import hashlib
import tempfile
from uuid import uuid4

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

passed = 0
failed = 0


def check(name, condition):
    global passed, failed

    if condition:
        passed += 1
        print(f"[PASS] {name}")
    else:
        failed += 1
        print(f"[FAIL] {name}")


def _run_checks():
    # Create an independent fixture; never read the demonstration catalog.
    data = b"# Neural Networks\n\nNeural networks learn representations.\nEvaluation uses held-out data.\n"
    document = {
        "document_id": str(uuid4()),
        "original_path": "input/neural_networks.md",
        "current_path": "data/courses/neural_networks.md",
        "title": "Neural Networks",
        "category": "courses",
        "content_hash": hashlib.sha256(data).hexdigest(),
        "classification_confidence": "high",
        "classification_reason": "Synthetic course fixture",
        "indexing_status": "not_indexed",
        "note": "",
    }
    source = WORKSPACE / document["current_path"]
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_bytes(data)
    (WORKSPACE / "catalog.json").write_text(
        json.dumps([document], indent=2), encoding="utf-8"
    )
    lines = data.decode("utf-8").splitlines()

    excerpt = {
        "excerpt_id": "test-neural-networks",
        "document_id": document["document_id"],
        "original_path": document["original_path"],
        "current_path": document["current_path"],
        "title": document["title"],
        "category": document["category"],
        "text": "\n".join(lines),
        "start_line": 1,
        "end_line": len(lines),
        "content_hash": hashlib.sha256(data).hexdigest(),
    }

    canonical_id = (
        f"{document['document_id']}:1-{len(lines)}"
    )

    # Test 1: Initially empty index.
    result = count_excerpts()
    check(
        "Initial index is empty",
        result.get("ok") and result.get("count") == 0,
    )

    # Test 2: Valid excerpt.
    result = upsert_excerpts([excerpt])
    print("Valid upsert:", result)

    check(
        "Valid verbatim excerpt accepted",
        result.get("ok")
        and result.get("inserted_or_updated") == 1,
    )

    # Test 3: Canonical ID.
    check(
        "Deterministic excerpt ID",
        canonical_id in result.get("canonical_excerpt_ids", []),
    )

    # Test 4: Same excerpt with a different submitted ID.
    repeated = {
        **excerpt,
        "excerpt_id": "another-generated-id",
    }

    result = upsert_excerpts([repeated])

    check(
        "Repeated upsert succeeds",
        result.get("ok"),
    )

    result = count_excerpts()

    check(
        "Repeated upsert does not create duplicates",
        result.get("ok") and result.get("count") == 1,
    )

    # Test 5: Exact excerpt ID search.
    result = search_excerpts(excerpt_id=canonical_id)
    hits = result.get("hits", [])

    check(
        "Exact excerpt ID search",
        result.get("ok")
        and len(hits) == 1
        and hits[0]["excerpt_id"] == canonical_id,
    )

    # Test 6: Exact document ID search.
    result = search_excerpts(
        document_id=document["document_id"]
    )

    hits = result.get("hits", [])

    check(
        "Exact document ID search",
        result.get("ok")
        and len(hits) == 1
        and hits[0]["document_id"] == document["document_id"],
    )

    # Tests 7-14: Invalid excerpts.
    invalid_cases = [
        (
            "Incomplete excerpt rejected",
            {"text": lines[0]},
        ),
        (
            "Empty excerpt rejected",
            {"text": ""},
        ),
        (
            "Modified text rejected",
            {"text": excerpt["text"] + " invented text"},
        ),
        (
            "Incorrect hash rejected",
            {"content_hash": "0" * 64},
        ),
        (
            "Unknown document ID rejected",
            {"document_id": str(uuid4())},
        ),
        (
            "Invalid starting line rejected",
            {"start_line": 0},
        ),
        (
            "Invalid ending line rejected",
            {"end_line": len(lines) + 100},
        ),
        (
            "Path traversal rejected",
            {"current_path": "../outside.txt"},
        ),
    ]

    for name, changes in invalid_cases:
        invalid_excerpt = changes if name == "Incomplete excerpt rejected" else {
            **excerpt,
            **changes,
        }

        result = upsert_excerpts([invalid_excerpt])

        check(
            name,
            result.get("ok") is False
            and result.get("rejected_count") == 1
            and result.get("inserted_or_updated") == 0,
        )

        print("  Rejection:", result.get("rejected"))

    # Test 15: Partial batch success.
    result = upsert_excerpts([
        excerpt,
        {
            **excerpt,
            "excerpt_id": "invalid-batch-item",
            "text": "",
        },
    ])

    check(
        "Partial batch success reported correctly",
        result.get("ok") is False
        and result.get("inserted_or_updated") == 1
        and result.get("rejected_count") == 1,
    )

    # Test 16: Invalid search size.
    result = search_excerpts("neural", size=1000)

    check(
        "Invalid search size rejected",
        result.get("ok") is False,
    )

    # Test 17: Final count remains unchanged.
    result = count_excerpts()

    check(
        "Final excerpt count remains one",
        result.get("ok") and result.get("count") == 1,
    )


def test():
    # Isolate environment and import-time MCP configuration in a fresh process.
    import subprocess
    result = subprocess.run([sys.executable, str(pathlib.Path(__file__).resolve())], cwd=ROOT, timeout=180)
    assert result.returncode == 0, f"MCP verification subprocess failed: {result.returncode}"


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="lab01_mcp_test_") as tmp:
        test_index = f"lab01_excerpts_test_{uuid4().hex}"
        os.environ["ELASTIC_INDEX"] = test_index
        os.environ["WORKSPACE"] = tmp

        # Import only after setting the isolated environment.
        from workspace.mcp_es_server import (
            ES, INDEX, WORKSPACE, upsert_excerpts,
            search_excerpts, count_excerpts,
        )

        if INDEX != test_index or WORKSPACE != pathlib.Path(tmp).resolve():
            raise RuntimeError("Test isolation failed; refusing to run")

        print(f"Temporary test workspace: {WORKSPACE}")
        print(f"Temporary test index: {INDEX}")
        try:
            _run_checks()
        finally:
            try:
                ES.indices.delete(index=test_index, ignore_unavailable=True)
                print(f"Temporary index deleted: {test_index}")
            finally:
                ES.close()

    print("Temporary workspace removed.")
    print("\n========== TEST SUMMARY ==========")
    print(f"Passed: {passed}")
    print(f"Failed: {failed}")
    print(f"Total:  {passed + failed}")
    sys.exit(1 if failed else 0)
