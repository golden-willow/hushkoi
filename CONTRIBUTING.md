# Contributing to Hushkoi

Work with fictional PDFs only. Create examples with `.venv/bin/python -m hushkoi.samples` or build the smallest synthetic case in the test suite. Keep model weights, dependency caches, workspace files, personal settings, and generated exports out of patches.

## Repository layout

| Path | Responsibility |
| --- | --- |
| `hushkoi/app.py` | Loopback boundary, session API, and static file serving |
| `hushkoi/service.py`, `hushkoi/worker.py` | Session state, job scheduling, and bounded native work |
| `hushkoi/detection.py`, `hushkoi/model.py` | Rules, offsets, aliases and local model inference |
| `hushkoi/pdf.py` | Extraction, OCR, coordinate mapping, text masking and verified raster output |
| `hushkoi/static/` | Bundled review and export interface |
| `scripts/`, `tests/` | Setup, benchmark, local OCR helper and regression tests |

Install with `./scripts/setup.sh`. Deterministic-only tests and an optional real-model integration test use the same API. Run both with `HUSHKOI_TEST_MODEL=1 .venv/bin/python -m pytest -q` when the model is installed. On macOS compile the Vision helper during setup. Linux CI installs Tesseract and checks its fallback path.

When updating dependencies, regenerate `uv.lock`, review the license and security implications, and rerun the synthetic suite on Apple Silicon. When updating the model, adjust the pinned revision, file sizes and hashes together. Run the real-model, offline and benchmark checks against the actual released artifacts. Changes to raster export need independent verification of extracted image pixels, original dimensions, text selection, annotation removal and source-object exclusion.

Before a public release, get an independent review of the security boundary, validate both workflows from a clean macOS checkout, test representative synthetic OCR and forms at the supported DPI settings, review third-party notices, and enable private vulnerability reporting.
