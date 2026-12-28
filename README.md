# Hushkoi

**Keep the context. Hide the details.**

Hushkoi helps you redact sensitive PDFs before sharing them. It runs locally, suggests regions containing names, addresses, account numbers, and other identifiers, and lets you decide what to cover before exporting. The exported PDF preserves the visible layout and replaces the approved regions with solid black pixels.

![Hushkoi review screen showing suggested redactions and a masked account number in a fictional bank statement](docs/screenshots/review.jpg)

*A fictional sample statement. The sidebar shows findings by page, and the preview updates as you redact.*

## Install

The initial supported platform is Apple Silicon macOS 14 or newer with the Xcode Command Line Tools. Hushkoi was developed on an arm64 Mac with 16 GiB of unified memory. Linux with Tesseract is a portability target. Intel macOS and Windows are outside the initial support scope.

Install the prerequisites if needed, then clone the repository and run setup:

```sh
xcode-select --install     # Only if the Xcode Command Line Tools are missing
brew install uv           # Only if uv is missing
git clone https://github.com/golden-willow/hushkoi.git
cd hushkoi
./scripts/setup.sh
./scripts/start.sh
```

Open [127.0.0.1:8765](http://127.0.0.1:8765). Stop the server with **Ctrl-C**. Start on a different loopback port with `./scripts/start.sh --port 8787`.

Setup installs Python 3.12 and the exact dependencies from `uv.lock`, builds the Apple Vision helper, and downloads roughly 0.95 GB of model data. It reports progress and verifies the byte length and SHA-256 of each pinned file. Allow several GiB for Python, model, build cache, source copies, and temporary exports. Setup requires internet access. Starting and using the app after setup works offline. No account or API key is required.

To fetch or repair only the model, run `.venv/bin/python -m hushkoi.model download`. The files live under `.local/model/` and are verified again on worker initialization. For a rules-only run, use `./scripts/setup.sh --skip-model` and `./scripts/start.sh --rules-only`. Use the rules-only mode with heightened page review.

For experimental Linux use, install `uv`, Tesseract and the English OCR data, then use the same scripts. Apple Vision OCR and visual barcode detection are available on macOS. Linux falls back to Tesseract OCR and calls out pages for manual barcode review.

## Use Hushkoi

1. **Add PDFs** by dragging them into the workspace or selecting multiple files. Use the trash button beside a PDF to remove it from the batch. Use **Try sample PDFs** for a fictional batch. Select **Scan documents** for your own queued PDF copies.
2. **Review findings by page**. Use **Redact all findings** for the current PDF or decide individual findings with **Redact** and **Keep visible**. **Reset to pending** reopens findings on the current page. **Add region** places a transparent pending rectangle. Select a rectangle, drag any corner to resize it, or press Delete to remove it. The source area is visible while you resize.
3. **Organize the batch**. Use **Document options** to reorder or remove documents.
4. **Mark PDF reviewed** once you have inspected all its pages and warnings. Check handwriting, signatures, codes and uncaught identifiers against the original pages.
5. **Export redacted PDFs**. Download each verified PDF individually or download the batch as a ZIP.
6. **Clear session** when finished to remove workspace copies and generated exports. Your saved downloads remain wherever you put them.

![Hushkoi export screen with three verified redacted PDFs and a batch ZIP](docs/screenshots/export.jpg)

*Verified PDF downloads and the batch ZIP for the fictional examples.*

## What the export contains

Hushkoi rasterizes each page, burns in the chosen masks, and embeds only the resulting images in a new PDF. The output has no selectable text layer, original attachments, or removable redaction annotations. Visual readers can still examine visible areas, but OCR can misread numbers and other small text. Check critical values against the source. Higher PDF resolution gives sharper images and larger files.

## How it works

- **FastAPI and static browser assets** provide the loopback workspace. Documents are streamed into private temporary files with per-session access controls.
- **A bounded subprocess** handles native document parsing, raster rendering, OCR and model inference. A persistent worker loads the model once and processes pages incrementally. Canceling a running job can restart the worker.
- **OpenAI Privacy Filter** uses the official Q4 ONNX graph and an offline tokenizer from revision `7ffa9a043d54d1be65afb281eddf0ffbe629385b`. ONNX Runtime uses CPU by default. Its Core ML execution provider is an experimental developer option via `HUSHKOI_COREML=1`. The Python decoder applies BIOES constraints across overlapping token windows.
- **PyMuPDF and Pillow** extract text, mask pixels and write new image-only PDFs. Verification reopens each file and checks the allowed object structure, image pixels, rendered masks and absence of selectable text or source metadata.
- **Apple Vision** handles on-device English OCR and visual QR/barcode detection. Deterministic rules complement the model with contextual identifiers, exact names, custom patterns and allowlists.

Load limits include 100 PDFs per batch, 64 MiB per PDF, 1 GiB of source data per batch, 160 pages per document and 600 pages per batch. Text, redaction counts, rendered pixels, exported bytes, worker memory and run time also have limits. The UI reports failures and allows retry or removal. Large, complex PDFs may need smaller batches or lower PDF export DPI.

## Limitations

Detection is designed primarily for English. OCR can misrecognize text, and the document structure is approximate on multi-column, irregular, skewed, and image-heavy content. Hushkoi detects supported QR codes and barcodes with Apple Vision, and flags images or labeled signature areas for review. Handwriting and unlabeled signatures need manual inspection. Password-protected PDFs are supported when PyMuPDF can decrypt them with a supplied PDF password. Standard annotation appearances are excluded during rendering. Unsupported or malformed pages can fail processing, and failed documents must be retried or removed before export.

Image-only export prevents recovery of the content covered by approved pixel masks from the generated PDF objects. Missed regions remain visible, and remaining facts may identify a person even after all direct identifiers are removed. See [SECURITY.md](SECURITY.md) for the threat model and offline verification steps.

## Development

```sh
.venv/bin/python -m hushkoi.samples
.venv/bin/python -m pytest -q
HUSHKOI_TEST_MODEL=1 .venv/bin/python -m pytest -q
.venv/bin/python -m scripts.benchmark --documents 20 --dpi 300
```

The tests create fictional PDFs and independently inspect redacted PDF objects and extracted image pixels with pypdf. The benchmark reports wall time plus worker and server peak resident memory. See [CONTRIBUTING.md](CONTRIBUTING.md) for reproducibility and release checks.

### Measured synthetic benchmark

Apple Silicon macOS 27.3.1, 16 GiB unified memory, CPU ONNX inference. The batch contained 20 fictional PDFs and 36 pages, including four scanned or mixed-content pages. The test run blocked all network sockets with a macOS sandbox profile.

| Stage | Measurement |
| --- | ---: |
| Document scan, including first model load | 13.88 s, 2.59 pages/s |
| Final text scan | 8.02 s |
| Verified text, 300 DPI PDFs and ZIP export | 14.60 s, 2.47 pages/s |
| Worker peak RSS across all stages | 1,590.9 MiB |
| Server and in-process test client peak RSS | 116.1 MiB |

These are single-run measurements on fictional inputs. OCR-heavy batches and complex pages can take longer.

## License and sources

Hushkoi is licensed under [GNU AGPL v3](LICENSE). PyMuPDF and MuPDF are offered under AGPL or a commercial license. Hushkoi uses their AGPL distribution for text geometry and raster rendering. The published model weights retain their Apache 2.0 license and are downloaded from the publisher. See [THIRD_PARTY.md](THIRD_PARTY.md).

Official references cover the model, runtime, PDF coordinates and OCR. [OpenAI Privacy Filter release](https://openai.com/index/introducing-openai-privacy-filter/) · [Pinned model files](https://huggingface.co/openai/privacy-filter/tree/7ffa9a043d54d1be65afb281eddf0ffbe629385b) · [ONNX Runtime privacy](https://github.com/microsoft/onnxruntime/blob/main/docs/Privacy.md) · [ONNX Runtime Core ML provider](https://onnxruntime.ai/docs/execution-providers/CoreML-ExecutionProvider.html) · [PyMuPDF coordinates](https://pymupdf.readthedocs.io/en/latest/classes/page/geometry.html) · [Apple Vision OCR](https://developer.apple.com/documentation/vision/recognizetextrequest)
