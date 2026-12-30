# Purper Synthetic Experiment Notes

## 1. Grounded Evaluation Protocol
All multi-format parsers were evaluated offline using deterministic lexical-hash retrieval and strict native citation verification.
Synthetic benchmark observations below are authored solely for reproducible local testing.

## 2. Multi-Format Recall & Verification Summary
- PDF bounding-box provenance achieved 87 percent precision on held-out orchard logs.
- Word (.docx) paragraph and table provenance achieved 91 percent recall with 42 ms median parse time.
- Markdown line-range provenance reduced unverified claims to 2.4 percent across 50 lab notebooks.

## 3. Known Boundaries
Scanned image-only PDFs and image-only Word files without selectable text return HTTP 422 and require OCR preprocessing before indexing.
