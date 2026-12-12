---
name: organize-files
description: Inspect documents, classify them by content, move them into appropriate topic folders, and provide metadata for application-managed catalog updates.
---

# Procedure

## 1. Inspect files

1. List the input directory recursively or inspect its subdirectories.
2. Inspect every file using `cat` or `head` before moving it.
3. Do not classify files based only on filenames, extensions, or original directories.
4. Use the actual document content to determine its main subject and purpose.

## 2. Classify documents

- Choose the category based on the document's primary purpose,
  not merely its subject keywords.
- Technical subject matter does not automatically make a document
  a lecture.
- Documents explaining how to perform a procedure belong in
  `instructions`.
- Documents describing decisions or progress for a specific project
  belong in `projects`.
- Use `misc` only after considering all other categories.

Classification rules:

- Content takes priority over filenames and source directories.
- For documents covering multiple topics, choose the dominant topic
  or primary purpose.
- Do not use `misc` simply because a topic is unfamiliar.
- Empty files should be classified as `misc` with low confidence.
- Genuinely ambiguous documents may be classified as `misc` with low
  confidence. Explain the ambiguity.

## 3. Record classification metadata

For every file, determine:

- `classification_confidence`
- `classification_reason`

Confidence levels:

- `high`: The content clearly supports the selected category.
- `medium`: The document mostly fits the category but contains
  mixed or somewhat unclear content.
- `low`: The document is empty, ambiguous, or difficult to classify.

The reason must:

- Be based on inspected content.
- Explain why the selected category fits.
- Be concise, normally one sentence.
- Avoid relying on the filename or original directory.

## 4. Move documents

Move each document into:

`data/<category>/<filename>`

Pass both `classification_confidence` and `classification_reason`
to the `move` tool for every organization move.

Never overwrite existing files. If a destination exists, choose a
unique filename, such as `<stem>_v2.<ext>`.

Preserve meaningful nested directory structure when appropriate,
but never let the original directory determine the category.


## 5. Catalog

The catalog is maintained exclusively by the application.

The agent may read catalog.json to inspect existing document metadata,
but MUST NOT use the write tool to modify it.

For every organization move:
- Pass classification_confidence and classification_reason to move.
- Use the document_id and content_hash returned by move.
- Never invent or regenerate these values.
- Do not manually create or update catalog entries.

The application automatically creates new catalog records and updates
existing records after successful moves, preserving document identity
and valid metadata.


## 6. Report

Summarize the completed moves and report any unresolved files.