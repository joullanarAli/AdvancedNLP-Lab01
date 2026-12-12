
---
name: index-excerpts
description: Extract exact excerpts with line references, upsert them to Elasticsearch via MCP, and verify retrieval.
---

# Procedure

## 1. Identify target documents

1. Read `catalog.json` to obtain each target document's metadata.
2. Use the existing `document_id`, `current_path`, `title`, `category`, and `content_hash` from the catalog.
3. Never invent or regenerate a document ID.
4. Read each target file using `cat`.

## 2. Extract excerpts

For each document, select up to 3 useful excerpts (the whole file if it is very short).

Each excerpt must include:

- `excerpt_id`
- `document_id`
- `current_path`
- `original_path`
- `title`
- `category`
- `text` (verbatim)
- `start_line`
- `end_line` (1-based, inclusive)
- `content_hash`

Use a stable `excerpt_id` so that indexing the same excerpt again updates the existing record instead of creating a duplicate.

## 3. Index excerpts

1. Call MCP `upsert_excerpts` with the selected excerpts.
2. Check the returned `inserted_or_updated` and `rejected` values.
3. Report any rejected excerpts and their reasons.

## 4. Verify retrieval

1. Keep a record of every submitted excerpt_id, document_id, and current_path.
2. After upserting, use count_excerpts to check the indexed document counts where appropriate.
3. Call search_excerpts with queries relevant to the submitted excerpts.
4. For every returned hit, compare:
  - excerpt_id with the submitted excerpt IDs.
  - document_id with the corresponding catalog document ID.
  - current_path with the catalog path.
5. Count a newly indexed excerpt as retrieval-verified only when the returned identifiers and path match the submitted metadata.
6. Do not count old records with different IDs as successful verification.
7. If a submitted excerpt is not returned, report it as not retrieval-verified. Do not claim that all excerpts were verified.
8. Distinguish between:
  - Successfully indexed: Elasticsearch confirmed the write.
  - Retrieval-verified: a search returned the expected excerpt with matching metadata.
Report the number of successfully indexed excerpts and the number of retrieval-verified excerpts separately.

## 5. Handle moved documents

The application synchronizes the Elasticsearch path and category when an already-indexed document is moved.

Do not re-upsert excerpts merely because a document was moved. Re-index only when its content or excerpt selection changes, or when synchronization has failed and needs recovery.