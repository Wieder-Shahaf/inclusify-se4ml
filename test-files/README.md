# Sample documents

Six real academic papers, kept here so the analysis feature can be tried
without hunting for a suitable file. They are the corpus the detector was
exercised against during development, and they are representative of the
intended input: historical and clinical writing on gender and sexuality, the
kind of text that carries outdated or pathologising terminology by convention
rather than intent.

Upload any of them from **Analyze**. A signed-in account routes the upload
through the queue, so it appears in **My Analyses** as `queued` → `running` →
`done`; the report can then be downloaded, or sent for a further review from
the same row.

| File | Pages | Why it is here |
|---|---|---|
| `OA-A3_Aversion Therapy for Homosexuality.pdf` | 1 | Shortest of the set — the fastest end-to-end run |
| `OA-A5_Transsexualism.pdf` | 1 | Dense clinical vocabulary in a single page |
| `OA-A7_Transsexualism observed.pdf` | 1 | Short, and scores mid-range rather than at either extreme |
| `3_Transsexualism_ a medical perspective.pdf` | 2 | Diagnostic framing throughout; the lowest-scoring of the six |
| `OA-A8_Boyish Mannerisms and Womanly Coquetry…pdf` | 17 | A longer run — worth watching in the queue |
| `OA-A10_How gender dysphoria and incongruence became medical diagnoses.pdf` | 8 | A historical review that quotes older terminology while discussing it |

All are text-layer PDFs, so extraction reads them directly rather than falling
back to OCR. Files prefixed `OA-` are open-access publications.

A note on the scores: these are not a benchmark. The clean-text score is the
percentage of characters not flagged, so a long paper with a handful of dated
phrases still scores high. The point of these files is to see the pipeline run
end to end on real input, not to measure detection quality — §7 of the final
report is explicit that detection quality is not what this submission claims.
