
---
name: index-excerpts
description: Extract exact line-based excerpts, upsert them to Elasticsearch through MCP, and verify retrieval using canonical excerpt identifiers.
---

# Procedure

## 1. Identify target documents

Determine which documents the user requested to index.

1. Obtain authoritative metadata from catalog.json or confirmed recent
   move results.
2. Use existing document metadata.
3. Read each target document using cat.
4. Check whether the returned content is truncated.
5. If necessary, inspect additional source sections using head, tail,
   or grep.

Never invent or regenerate document IDs or content hashes.

Do not index unrelated documents.

If a document is not cataloged, report that it must be organized or
registered before indexing.

## 2. Select excerpts

Select up to three useful excerpts per document.

- For very short documents, use the whole document as one excerpt.
- For longer documents, select informative contiguous line spans.
- Prefer excerpts that contain meaningful information for retrieval.
- Do not select empty or whitespace-only excerpts.
- Do not summarize or paraphrase source content.
- Do not combine noncontiguous lines into one excerpt.

If the user requests a specific valid line range, respect that range.

## 3. Construct exact excerpt text

Line numbers are one-based and inclusive.

The text must equal the selected source lines joined by newline
characters.

The equivalent Python representation is:

    lines = source_text.splitlines()
    text = "\n".join(lines[start_line - 1:end_line])

Preserve:
- Original words.
- Capitalization.
- Punctuation.
- Leading and trailing spaces within selected lines.
- Internal blank lines.
- The original order of selected lines.

Do not apply strip() to the excerpt.

Do not append an extra newline after the last selected line merely
because the source file ends with a newline.

An empty selected final line, if present in the actual line span,
must still be preserved.

Example source:

    # Project Alpha

    Build a navigational search UI.
    Stack: Python, Elasticsearch, FastAPI.

For lines 1 through 4, the correct JSON text representation is:

    "# Project Alpha\n\nBuild a navigational search UI.\nStack: Python, Elasticsearch, FastAPI."

Do not add an extra "\n" after "FastAPI.".

If exact source content or line numbers cannot be determined, do not
guess. Inspect the source further or report the limitation.

## 4. Construct excerpt metadata

Each submitted excerpt must include:

- excerpt_id
- document_id
- current_path
- original_path
- title
- category
- text
- start_line
- end_line
- content_hash

Use metadata from the catalog or confirmed application results.

The content_hash identifies the complete source document, not only
the selected excerpt.

Use this deterministic excerpt identifier format:

    <document_id>:<start_line>-<end_line>

Example:

    4e0ca374-6b85-4f46-8815-00f8a9212c47:1-4

The MCP server validates metadata and generates the canonical
excerpt ID.

Do not use filenames alone as excerpt identifiers.

The MCP server assigns indexed_at automatically.

## 5. Index excerpts

Call upsert_excerpts with the selected excerpts.

Inspect the returned fields:
- ok
- inserted_or_updated
- indexed_excerpt_ids
- canonical_excerpt_ids
- rejected
- rejected_count

Interpret results carefully:

- inserted_or_updated counts confirmed successful writes.
- indexed_excerpt_ids contains accepted submitted identifiers.
- canonical_excerpt_ids contains the actual stored identifiers.
- rejected contains unsuccessful excerpts and their reasons.
- ok=false may indicate partial success rather than total failure.

Do not discard confirmed successes merely because other excerpts
were rejected.

If an excerpt is rejected:
1. Inspect the rejection reason.
2. Recheck source content and authoritative metadata.
3. Correct the invalid argument when possible.
4. Retry only the rejected excerpt when the correction is safe.

Do not retry indefinitely.

If Elasticsearch is unavailable, report the failure.
Do not claim that an attempted write succeeded.

The application updates indexing status automatically.
Never modify catalog.json manually.

## 6. Verify exact retrieval

After indexing, verify confirmed successful writes using the actual
canonical excerpt identifiers.

Preferred verification:

    search_excerpts(
        excerpt_id="<canonical_excerpt_id>",
        document_id="<document_id>",
        size=1
    )

Alternatively, search using the exact document_id and inspect the
returned canonical excerpt IDs.

For exact verification:
- Omit keyword queries unless needed.
- Use an appropriate result size between 1 and 20.
- Do not rely solely on relevance ranking.

For each expected excerpt, compare:
- Canonical excerpt ID.
- Document ID.
- Current path.
- Original path.
- Category.
- Content hash.
- Start line.
- End line.
- Exact excerpt text.

Count an excerpt as retrieval-verified only when the expected
identifier and metadata match.

Do not count unrelated or older excerpts as verification of a new
write.

If a confirmed write cannot be retrieved, report it as indexed but
not retrieval-verified.

## 7. Verify relevance-based search

When relevant to the task, perform a keyword search using
search_excerpts.

Use meaningful terms from the indexed documents.

Report:
- Returned document paths.
- Excerpt identifiers.
- Line references.
- Relevant verbatim text.

Keyword search demonstrates retrieval usefulness but does not replace
exact identifier-based verification.

## 8. Verify idempotency when requested

When the user requests repeated indexing:

1. Call count_excerpts before indexing.
2. Submit the same document ID and line range.
3. Inspect the returned canonical excerpt ID.
4. Call count_excerpts after indexing.
5. Verify the stored excerpt using its canonical ID.

For an unchanged existing canonical excerpt, the total count should
remain unchanged.

Distinguish an updated record from a newly created record.

Do not claim that changed line ranges or legacy noncanonical IDs
necessarily refer to the same stored excerpt.

## 9. Handle moved documents

Moving an existing document does not require re-indexing unchanged
excerpts.

The application automatically synchronizes:
- current_path
- category

The application preserves:
- document_id
- original_path
- content_hash when contents are unchanged
- existing excerpt IDs
- existing excerpt text

If synchronization fails:
- Report the pending status.
- Preserve the existing document identity.
- Allow the application to retry synchronization on subsequent turns.
- Do not re-upsert excerpts merely to repair a path change.

Re-index only when requested or when the intended indexing operation
requires new or updated excerpts.

## 10. Report results

Report separately:
- Number of target documents.
- Number of submitted excerpts.
- Number of confirmed successful writes.
- Number of rejected excerpts.
- Number of retrieval-verified excerpts.
- Unresolved errors.

Include canonical excerpt IDs and current paths where useful.

Never report all excerpts as successfully indexed or verified unless
the corresponding tool results support that claim.
