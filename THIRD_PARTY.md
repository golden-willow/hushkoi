# Third-party components

Hushkoi code is distributed under AGPL-3.0-only. Separate dependencies and model files retain their upstream licenses and notices. The setup script resolves its exact package artifacts through the checked-in `uv.lock`.

| Component | Upstream license or terms |
| --- | --- |
| PyMuPDF / MuPDF | Open-source AGPL or commercial. Hushkoi uses AGPL. [Upstream terms](https://pymupdf.readthedocs.io/en/latest/about.html) |
| OpenAI Privacy Filter graph, weights and tokenizer | Apache-2.0. [Pinned upstream model card](https://huggingface.co/openai/privacy-filter/blob/7ffa9a043d54d1be65afb281eddf0ffbe629385b/README.md) |
| ONNX Runtime | MIT and bundled third-party notices. [Upstream license](https://github.com/microsoft/onnxruntime/blob/main/LICENSE) |
| Hugging Face Tokenizers | Apache-2.0. [Upstream license](https://github.com/huggingface/tokenizers/blob/main/LICENSE) |
| FastAPI | MIT. [Upstream license](https://github.com/fastapi/fastapi/blob/master/LICENSE) |
| Uvicorn | BSD-3-Clause. [Upstream license](https://github.com/encode/uvicorn/blob/master/LICENSE.md) |
| NumPy | BSD-3-Clause and bundled third-party notices. [Upstream license](https://github.com/numpy/numpy/blob/main/LICENSE.txt) |
| Pillow | MIT-CMU. [Upstream license](https://github.com/python-pillow/Pillow/blob/main/LICENSE) |
| regex | Apache-2.0 and CNRI-Python. [Upstream licenses](https://github.com/mrabarnett/mrab-regex) |
| Apple Vision | Part of macOS. Hushkoi uses the system framework and bundles no Apple SDK code or binaries. [Framework documentation](https://developer.apple.com/documentation/vision) |
| Tesseract | Apache-2.0. An optional system installation for Linux OCR. [Upstream license](https://github.com/tesseract-ocr/tesseract/blob/main/LICENSE) |

Development tests also use pytest, HTTPX, pypdf and qrcode. Preserve the package license and notice files if redistributing dependencies or artifacts. For bundled binaries, audit the full transitive package set and preserve required corresponding source and notices.
