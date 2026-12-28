"""Disposable subprocess for native PDF, OCR and model workloads."""

from base64 import b64encode
from dataclasses import asdict
import json
import os
from pathlib import Path
import resource
import sys

from .detection import Settings, detect
from .model import PrivacyFilter
from .pdf import DocumentError, extract_page, export_pdf, open_pdf, render_preview

MODEL = None


def resident_mb():
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(peak / (1024 ** 2 if sys.platform == "darwin" else 1024), 1)


def deny_network(event, arguments):
    if event in {"socket.connect", "socket.getaddrinfo", "socket.gethostbyname", "socket.sendto"}:
        raise PermissionError("Worker networking is disabled.")


def run(operation, args):
    global MODEL
    if operation == "load":
        MODEL = PrivacyFilter()
        return MODEL.provider
    if operation == "inspect":
        with open_pdf(args["path"], args["password"]) as pdf:
            return {"pages": pdf.page_count, "repaired": pdf.is_repaired}
    if operation == "page":
        with open_pdf(args["path"], args["password"]) as pdf:
            return extract_page(pdf[args["index"]], Settings.model_validate(args["settings"]), MODEL)
    if operation == "preview":
        return b64encode(render_preview(args["path"], args["password"], args["index"], args["boxes"])).decode()
    if operation == "export":
        return export_pdf(args["path"], args["password"], Path(args["target"]), args["pages"], args["dpi"])
    if operation == "archive":
        from .service import write_archive
        write_archive(Path(args["path"]), [Path(member) for member in args["members"]])
        return None
    if operation == "detect":
        text = args["text"]
        settings = Settings.model_validate(args["settings"])
        # Model windows bound inference inside detect. Using the draft once
        # avoids re-scanning overlaps and lets rules match across line breaks.
        hits, warnings = detect(text, settings, MODEL, final=True)
        if len(hits) > 5000:
            raise DocumentError("Too many concerns for final review. Split this batch.")
        return {"hits": [{**asdict(hit), "value": text[hit.start:hit.end]} for hit in hits],
                "warnings": warnings}
    raise ValueError("Unknown worker operation.")


def main():
    os.umask(0o077)
    sys.addaudithook(deny_network)
    if sys.platform.startswith("linux"):
        resource.setrlimit(resource.RLIMIT_AS, (8 * 1024 ** 3, 8 * 1024 ** 3))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    for line in sys.stdin:
        try:
            command = json.loads(line)
            result = {"result": run(command["op"], command["args"])}
        except DocumentError as error:
            result = {"error": str(error)}
        except Exception:
            result = {"error": "The local worker could not complete this operation."}
        result["peak_mb"] = resident_mb()
        sys.stdout.write(json.dumps(result, ensure_ascii=True, allow_nan=False) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
