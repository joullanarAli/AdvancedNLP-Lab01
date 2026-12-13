
import os
import sys
import pathlib
import tempfile
from uuid import uuid4

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _run_checks():
    with tempfile.TemporaryDirectory() as tmp:
        # Simulate an unavailable Elasticsearch endpoint.
        os.environ["ELASTIC_URL"] = "http://127.0.0.1:1"
        os.environ["ELASTIC_INDEX"] = (
            f"lab01_excerpts_test_{uuid4().hex[:8]}"
        )
        os.environ["WORKSPACE"] = tmp

        from workspace.mcp_es_server import (
            _ensure_index,
            upsert_excerpts,
            search_excerpts,
            count_excerpts,
            update_path,
        )

        passed = 0

        def check(name, condition):
            nonlocal passed

            assert condition, f"[FAIL] {name}"

            passed += 1
            print(f"[PASS] {name}")

        def structured_error(result):
            return (
                isinstance(result, dict)
                and result.get("ok") is False
                and isinstance(result.get("error"), str)
                and bool(result["error"])
            )

        # Test 1: Index availability.
        check(
            "Unavailable Elasticsearch detected",
            _ensure_index() is False,
        )

        # Test 2: Count failure.
        result = count_excerpts()
        print("Count result:", result)

        check(
            "Count returns structured error",
            structured_error(result),
        )

        # Test 3: Search failure.
        result = search_excerpts("BM25")
        print("Search result:", result)

        check(
            "Search returns structured error",
            structured_error(result),
        )

        # Test 4: Upsert failure.
        result = upsert_excerpts([
            {
                "excerpt_id": "test-excerpt",
                "document_id": str(uuid4()),
                "current_path": "data/courses/test.md",
                "text": "Test excerpt",
                "start_line": 1,
                "end_line": 1,
                "content_hash": "0" * 64,
            }
        ])

        print("Upsert result:", result)

        check(
            "Upsert returns structured error",
            structured_error(result),
        )

        # Test 5: Path synchronization failure.
        result = update_path(
            str(uuid4()),
            "data/projects/test.md",
        )

        print("Update result:", result)

        check(
            "Path update returns structured error",
            structured_error(result),
        )

        print("\n========== TEST SUMMARY ==========")
        print(f"Passed: {passed}")
        print("Failed: 0")
        print("Total:  5")


def test():
    # Isolate environment and import-time MCP configuration in a fresh process.
    import subprocess
    result = subprocess.run([sys.executable, str(pathlib.Path(__file__).resolve())], cwd=ROOT, timeout=180)
    assert result.returncode == 0, f"MCP verification subprocess failed: {result.returncode}"


if __name__ == "__main__":
    _run_checks()
