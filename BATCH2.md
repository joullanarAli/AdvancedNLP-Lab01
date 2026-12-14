# Batch 2 verification

Apply at repository root on lab04. Existing dependency pins unchanged.

```powershell
python -m compileall -q corpus_automation hierarchical_retrieval
python -m pytest tests/test_lab04_identity.py tests/test_lab04_reports.py -q
python -m pytest tests/ -q
python -m pip check
```

After checks, start `python -u -m corpus_automation.worker` and `python -u -m corpus_automation.detector` in separate terminals. Add completed Markdown files by atomic rename into workspace/input. Create the real schedule with `python -m corpus_automation.schedules create --seconds 300 --tokens 600000`. Inspect with `python -m corpus_automation.schedules status`; pause with `python -m corpus_automation.schedules pause`. Reports are in workspace/data/_reports, history in workspace/topic_reports.json and catalog entries in workspace/catalog.json. Run artifacts are in artifacts/topic-runs. Do not run manual writers concurrently.

Limitations: analysis samples up to three verified L2 fragments per document, merges normalized topic labels (not a semantic clustering algorithm), and preserves completed document results and shared budget across retries. An interrupted individual document can be analyzed again. Snapshot is taken when analysis obtains the writer lock, not at the precise scheduled timestamp. Publication can temporarily expose a catalog entry before indexing finishes; retry repairs it. Move journal covers the move/catalog gap for Temporal ingestion on the same filesystem. Live Temporal, model, ES and Worker restart tests are still required. Do not treat the preliminary tests as end-to-end proof.
