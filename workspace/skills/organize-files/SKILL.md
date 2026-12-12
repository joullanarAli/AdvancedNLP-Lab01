
---
name: organize-files
description: Inspect documents, classify them by content, move them safely into topic folders, and provide metadata for application-managed catalog updates.
---

# Procedure

## 1. Determine the scope

Identify the files or directories the user requested to organize.

- Organize only the requested files.
- If the user requests all input files, inspect input/ recursively.
- Do not organize unrelated files.
- Do not assume a fixed number of documents.
- Newly added files may appear between conversational turns.

## 2. Inspect documents

1. List the requested directory using ls.
2. Identify the candidate documents.
3. Inspect every document using cat or head before moving it.
4. If content is truncated, inspect additional relevant sections using
   head, tail, or grep when necessary.
5. Determine the document's primary purpose from its actual content.

Do not classify documents solely from filenames, extensions, or
original directories.

An empty file is a valid document and must not be discarded.

## 3. Classify documents

Use the following categories:

### courses

Educational and study materials, including:
- Lectures and lecture notes.
- Course summaries.
- Academic explanations.
- Study notes and learning resources.
- Explanations of algorithms, models, and theoretical concepts.

### instructions

Procedural and operational materials, including:
- Setup instructions.
- Configuration guides.
- Tool usage instructions.
- Technical procedures.
- Step-by-step operational documentation.

### projects

Materials related to specific projects, including:
- Project proposals.
- Project requirements.
- Implementation plans.
- Project progress reports.
- Meeting notes about project decisions.
- Project-specific architecture and design descriptions.

### misc

Documents that cannot be confidently assigned to another category,
including:
- Empty files.
- Genuinely ambiguous notes.
- Unrelated fragments without a clear primary purpose.

Classification rules:

- Content takes priority over filenames and source directories.
- Classify by primary purpose, not isolated technical keywords.
- Technical subject matter does not automatically imply courses.
- A procedural document belongs in instructions even if it discusses
  academic or technical concepts.
- A project-specific document belongs in projects even if it explains
  algorithms or technologies.
- For mixed-topic documents, choose the dominant purpose.
- Use misc only after considering the other categories.
- Do not use misc merely because a topic is unfamiliar.
- Respect valid explicit user-requested destinations.

## 4. Determine classification metadata

For every document, provide:

- classification_confidence
- classification_reason

Confidence levels:

- high: The content clearly supports the selected category.
- medium: The document mostly fits the category but contains mixed
  or somewhat unclear content.
- low: The document is empty, genuinely ambiguous, or lacks enough
  information for confident classification.

Classification reasons must:
- Be grounded in inspected content.
- Explain the selected category.
- Be concise, normally one sentence.
- Avoid relying solely on filenames or original paths.

Classify empty documents as misc with low confidence.

For an explicit user-requested destination that differs from the
content-based classification, explain the user's requested relocation
in the classification reason.

## 5. Choose a safe destination

The normal destination format is:

data/<category>/<filename>

Preserve meaningful nested directories when appropriate, while keeping
the selected category directly under data/.

Never overwrite an existing file.

If the intended destination already exists:
1. Preserve the existing destination file.
2. Preserve the source file until a safe move is possible.
3. Select an available alternative filename, such as:
   - <stem>_v2.<extension>
   - <stem>_v3.<extension>
4. Continue only after selecting a valid destination.

Do not assume that two files with identical names contain identical
content.

Do not delete or merge files merely because their names or contents
appear similar.

For an explicit move to an exact destination, report a collision rather
than silently choosing a different destination unless the user has
authorized automatic renaming.

## 6. Move documents

Call move with:
- source
- destination
- classification_confidence
- classification_reason

Inspect the result of every move.

If the move succeeds:
- Record the returned document_id.
- Record the returned content_hash.
- Record the actual destination.
- Inspect synchronization information when present.

If the move fails:
- Report the reason.
- Correct the destination only when appropriate.
- Do not claim that the source was moved.

Never invent or regenerate document IDs or content hashes.

## 7. Catalog and synchronization

The catalog is maintained exclusively by the application.

The application automatically:
- Creates records for newly organized documents.
- Updates existing records after successful moves.
- Preserves document identity.
- Persists classification metadata.
- Synchronizes existing Elasticsearch excerpts when paths change.
- Records pending synchronization failures for later retry.

The agent may read catalog.json but MUST NOT modify it using write.

Do not manually update catalog entries.
Do not re-index documents merely because their paths changed.

A successful filesystem move with pending Elasticsearch synchronization
must be reported as a successful move with an unresolved sync issue.

## 8. Verify and report

After organization:
1. Verify the resulting directory structure using ls.
2. Check whether requested input files remain.
3. Report successful moves and unresolved files.

For each completed move, report:
- Source path.
- Destination path.
- Category.
- Classification confidence.
- Brief classification reason.

Also report:
- Filename collisions and alternative destinations.
- Empty or ambiguous documents.
- Failed moves.
- Pending synchronization, when applicable.

Do not claim all files were organized if requested files remain unmoved.

Do not perform indexing unless the user also requested it.
