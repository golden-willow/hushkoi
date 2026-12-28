"""Run the fictional end-to-end batch without opening a listener."""

import argparse
from pathlib import Path
import resource
import sys
import tempfile
import time

from fastapi.testclient import TestClient
import pymupdf

from hushkoi.app import build_app
from hushkoi.samples import sample

ORIGIN = "http://127.0.0.1:8765"


def raster_example(pdf_bytes, hybrid):
    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as source, pymupdf.open() as target:
        page = target.new_page(width=612, height=792)
        if hybrid:
            page.insert_text((40, 20), "Fictional mixed-content example")
        page.insert_image(pymupdf.Rect(0, 25, 612, 792), stream=source[0].get_pixmap(dpi=170).tobytes("png"))
        return target.tobytes(deflate=True)


def wait(client):
    expiry = time.monotonic() + 600
    while time.monotonic() < expiry:
        status = client.get("/api/state").raise_for_status().json()
        if not status["busy"]:
            return status
        time.sleep(.05)
    raise RuntimeError("Benchmark operation timed out")


def run(count, dpi, rules):
    text_pdf = sample(pages=2)
    scan_pdf = raster_example(text_pdf, False)
    mixed_pdf = raster_example(text_pdf, True)
    with tempfile.TemporaryDirectory(prefix="hushkoi-bench-") as directory:
        app = build_app(runtime=Path(directory), rules_only=rules)
        with TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 49000)) as client:
            config = client.get("/api/session").raise_for_status().json()
            client.headers.update({"Origin": ORIGIN, "X-Hushkoi-CSRF": config["csrf"]})

            def post(path, body=None):
                return client.post(path, json=body).raise_for_status()

            for index in range(count):
                contents = scan_pdf if index % 10 == 8 else mixed_pdf if index % 10 == 9 else text_pdf
                client.post("/api/upload", content=contents, headers={
                    "X-Hushkoi-Filename": f"fictional-{index + 1}.pdf", "Content-Type": "application/pdf"
                }).raise_for_status()
            started = time.perf_counter()
            post("/api/scan")
            scan = wait(client)
            scan_seconds = time.perf_counter() - started
            docs = scan["documents"]
            if any(doc["status"] != "ready" for doc in docs):
                raise RuntimeError(scan["message"])
            post("/api/decisions", {"decision": "approved"})
            post("/api/review", {"acknowledge": True})
            draft = client.get("/api/text").raise_for_status().json()["text"]
            started = time.perf_counter()
            post("/api/check", {"text": draft})
            check = wait(client)
            check_seconds = time.perf_counter() - started
            if not check["check"]:
                raise RuntimeError(check["message"])
            started = time.perf_counter()
            post("/api/export", {"mode": "both", "text": draft, "dpi": dpi,
                                 "acknowledge": True, "acknowledge_concerns": True})
            export = wait(client)
            export_seconds = time.perf_counter() - started
            if not export["downloads"]:
                raise RuntimeError(export["message"])
            pages = sum(doc["total"] for doc in docs)
            scan_docs = [doc for i, doc in enumerate(docs) if i % 10 in (8, 9)]
            ocr_warnings = sum(doc["warnings"] for doc in scan_docs)
            print(f"{count} documents, {pages} pages, {dpi} DPI")
            print(f"Model: {scan['model']['status']} ({scan['model']['provider'] or 'no model'})")
            print(f"Scan including initial model verification/load: {scan_seconds:.2f}s ({pages / scan_seconds:.2f} pages/s)")
            print(f"Final text scan: {check_seconds:.2f}s")
            print(f"Verified PDF + text + ZIP export: {export_seconds:.2f}s ({pages / export_seconds:.2f} pages/s)")
            print(f"Worker peak RSS over all stages: {export['model']['peak_mb']:.1f} MiB")
            scale = 1024 ** 2 if sys.platform == "darwin" else 1024
            print(f"Server + in-process test client peak RSS: {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / scale:.1f} MiB")
            print(f"OCR/image pages with expected review warnings: {ocr_warnings}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--documents", type=int, default=20, choices=range(1, 101), metavar="1-100")
    parser.add_argument("--dpi", type=int, default=300, choices=range(100, 401), metavar="100-400")
    parser.add_argument("--rules-only", action="store_true")
    args = parser.parse_args()
    run(args.documents, args.dpi, args.rules_only)


if __name__ == "__main__":
    main()
