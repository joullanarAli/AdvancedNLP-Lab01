# Lab02 Retrieval Research Report — reviewed revision

Review provenance: assistant-assisted offline revision of the original model-generated candidate; human approval pending. No new research or model execution was performed by the harness.

## Verified CONTROL Facts
The following five facts were extracted verbatim from `workspace/data/lab02_research/retrieval_experiments.md`:

1.  **CONTROL-A**: `retrieval_experiments.md:6`: "CONTROL-A: collection contains 12000 synthetic records."
2.  **CONTROL-B**: `retrieval_experiments.md:2070`: "CONTROL-B: relevance labels use grades 0 through 3."
3.  **CONTROL-C**: `retrieval_experiments.md:4150`: "CONTROL-C: evaluation cutoff is 20."
4.  **CONTROL-D**: `retrieval_experiments.md:6230`: "CONTROL-D: latency budget is 80 milliseconds."
5.  **CONTROL-E**: `retrieval_experiments.md:8310`: "CONTROL-E: holdout queries must never tune parameters."

## Document Analysis

### Retrieval Experiments (`retrieval_experiments.md`)
The primary experiment log contains numerous calculated examples of lexical and semantic retrieval performance. These entries explicitly state: "These calculated examples are not measured system performance" (`retrieval_experiments.md:5`). The document emphasizes that comparisons must use "identical relevance labels" and warns that "A larger candidate set may improve recall while increasing latency" (`retrieval_experiments.md:5`). Variants within the log show fluctuating precision and recall (e.g., Precision 0.3256, Recall 0.6087 at `retrieval_experiments.md:2042`), but these are synthetic illustrations, not empirical benchmarks.

### Evaluation Protocol (`evaluation_protocol.md`)
The protocol mandates strict methodological separation: "Report precision, recall and latency separately" (`evaluation_protocol.md:2`). It further warns against causal inference from synthetic data: "Do not infer causation from synthetic examples" (`evaluation_protocol.md:2`). This aligns with the disclaimer in the experiment log regarding the synthetic nature of the calculated metrics.

### Ranking Limitations (`ranking_limitations.md`)
This document highlights specific weaknesses in ranking methodologies. It notes that "BM25 depends on lexical overlap" and "Dense retrieval may miss exact identifiers" (`ranking_limitations.md:2`). It prescribes a comparative methodology: "Compare on identical queries and relevance judgments" (`ranking_limitations.md:2`).

## Comparison of Approaches
*   **Lexical vs. Semantic:** The research contrasts lexical (BM25) and semantic (dense) retrieval. Lexical methods suffer from dependency on exact term matches, while dense retrieval risks missing specific identifiers.
*   **Performance Trade-offs:** The synthetic data suggests a trade-off where expanding the candidate pool may improve recall while increasing latency, constrained by the 80ms budget defined in CONTROL-D.
*   **Methodological Consistency:** The protocol requires held-out queries and separate metrics; the limitations document requires identical queries and relevance judgments for comparison.

## Coverage and Limitations
*   **Coverage:** Evidence is drawn from three distinct sources: the experiment log, the protocol, and the limitations analysis. The CONTROL facts span the experiment log from line 6 to line 8310.
*   **Limitations:** The experiment log is explicitly marked as containing synthetic examples, not measured system performance. Therefore, the precision and recall figures cited in `retrieval_experiments.md` do not represent real-world system capabilities.
*   **Uncertainties:** The report does not contain measured latency values or actual production relevance judgments. No empirical ranking superiority or causal effect is established. No web evidence was used; all citations are local file references.

### Recorded coverage
The durable state records selective reads of retrieval_experiments.md at lines 1–40, 2040–2095, 4120–4175, 2068–2075, 4148–4155, 6228–6240, 8305–8315 and 8310–8310; both supporting documents at lines 1–2. The agent also read control_facts.json (lines 1–7), a verification fixture, so this is not a blinded fact-retrieval experiment. All five facts were independently present in the original document ranges. Unread portions were omitted under the selective-reading strategy; exhaustive coverage is not claimed.
