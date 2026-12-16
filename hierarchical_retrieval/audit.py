import argparse
import json
import os
from pathlib import Path

from elasticsearch import Elasticsearch
from .retrieval import Retrieval


def main():
    parser = argparse.ArgumentParser(
        description="Audit hierarchical corpus consistency."
    )

    parser.add_argument(
        "--manifest",
        default="test_data/lab03_manifest.json",
        help="Output manifest path.",
    )

    args = parser.parse_args()

    es = Elasticsearch(
        os.getenv("ELASTIC_URL", "http://localhost:9200"),
        request_timeout=30,
    )

    try:
        result = Retrieval(Path("workspace"), es).audit()

        target = Path(args.manifest)
        target.parent.mkdir(parents=True, exist_ok=True)

        target.write_text(
            json.dumps(
                result["manifest"],
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        print(json.dumps({
            k: v
            for k, v in result.items()
            if k != "manifest"
        }))

        print("Manifest:", target)

    finally:
        es.close()


if __name__ == "__main__":
    main()