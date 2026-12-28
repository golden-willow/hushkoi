"""Per-browser workspaces and scheduling for one bounded native worker."""

import asyncio
from contextlib import suppress
import ctypes
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import sys
import time
import zipfile

from .detection import Settings
from .model import installed
from .pdf import DocumentError, approved_boxes, sanitized_page

MAX_DOCS = 100
MAX_BYTES = 64 * 1024 ** 2
MAX_BATCH_BYTES = 1024 ** 3
MAX_BATCH_PAGES = 600
MAX_BATCH_CHARS = 650_000
MAX_EXPORT_BYTES = 768 * 1024 ** 2
SESSION_LIFETIME = 60 * 60
MAX_SESSIONS = 4

MAC_NETWORK_PROFILE = "(version 1) (allow default) (deny network*)"

STATUS = {
    "missing": "Privacy Filter is missing. Run setup to install it.",
    "waiting": "Verified model files will be checked during initialization.",
    "loading": "Verifying files, initializing ONNX Runtime, and warming up the model.",
    "ready": "Privacy Filter is loaded locally.",
    "error": "Privacy Filter could not initialize. Check setup or review with rules only.",
    "rules": "Rules-only mode was selected at startup.",
}


class DarwinRusage(ctypes.Structure):
    """Layout of rusage_info_v0 in the macOS SDK."""

    _fields_ = [
        ("uuid", ctypes.c_uint8 * 16),
        *((key, ctypes.c_uint64) for key in (
            "user_time", "system_time", "package_idle_wakeups", "interrupt_wakeups",
            "pageins", "wired_size", "resident_size", "physical_footprint",
            "start_time", "exit_time",
        )),
    ]


def process_rss(pid):
    if sys.platform == "darwin":
        info = DarwinRusage()
        library = ctypes.CDLL("/usr/lib/libproc.dylib")
        read = library.proc_pid_rusage
        read.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.POINTER(DarwinRusage)]
        read.restype = ctypes.c_int
        return info.resident_size if read(pid, 0, ctypes.byref(info)) == 0 else 0
    try:
        status = Path(f"/proc/{pid}/status").read_text()
    except OSError:
        return 0
    match = re.search(r"^VmRSS:\s+(\d+) kB", status, re.M)
    return int(match[1]) * 1024 if match else 0


class Worker:
    def __init__(self, rules_only=False):
        self.lock = asyncio.Lock()
        self.process = None
        self.status = "rules" if rules_only else "waiting" if installed() else "missing"
        self.provider = ""
        self.peak_mb = 0
        self.native_network_guard = None

    async def stop(self):
        process, self.process = self.process, None
        if process and process.returncode is None:
            with suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
            await process.wait()
        if self.status in {"ready", "loading"}:
            self.status = "waiting"
            self.provider = ""

    async def _exchange(self, operation, args):
        self.process.stdin.write(json.dumps({"op": operation, "args": args}, ensure_ascii=True).encode() + b"\n")
        await self.process.stdin.drain()
        line = await self.process.stdout.readline()
        if not line:
            raise OSError("Worker exited.")
        response = json.loads(line)
        self.peak_mb = max(self.peak_mb, response["peak_mb"])
        if "error" in response:
            raise DocumentError(response["error"])
        return response["result"]

    async def _guarded(self, operation, args, timeout):
        task = asyncio.create_task(self._exchange(operation, args))
        deadline = time.monotonic() + timeout
        try:
            while not task.done():
                wait = min(2, max(0, deadline - time.monotonic()))
                if await asyncio.wait({task}, timeout=wait) == ({task}, set()):
                    break
                if time.monotonic() >= deadline:
                    raise TimeoutError
                if process_rss(self.process.pid) > 5_500_000 * 1024:
                    raise MemoryError
            return task.result()
        finally:
            if not task.done():
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task

    async def _command(self):
        command = [sys.executable, "-m", "hushkoi.worker"]
        if sys.platform != "darwin":
            return command
        sandbox = ["/usr/bin/sandbox-exec", "-p", MAC_NETWORK_PROFILE]
        if self.native_network_guard is None:
            try:
                probe = await asyncio.create_subprocess_exec(
                    *sandbox, "/usr/bin/true", stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.DEVNULL,
                )
                self.native_network_guard = await probe.wait() == 0
            except OSError:
                self.native_network_guard = False
        return sandbox + command if self.native_network_guard else command

    async def call(self, operation, *, timeout=75, use_model=False, **args):
        async with self.lock:
            try:
                if self.process is None:
                    self.process = await asyncio.create_subprocess_exec(
                        *await self._command(),
                        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                        stderr=asyncio.subprocess.DEVNULL, limit=48 * 1024 ** 2, start_new_session=True,
                        env={**os.environ, "HF_HUB_OFFLINE": "1", "HF_HUB_DISABLE_TELEMETRY": "1",
                             "OMP_THREAD_LIMIT": "4", "TOKENIZERS_PARALLELISM": "false",
                             "ORT_DISABLE_TELEMETRY": "1"},
                    )
                if use_model and self.status == "waiting":
                    self.status = "loading"
                    try:
                        self.provider = await self._guarded("load", {}, 120)
                        self.status = "ready"
                    except (DocumentError, TimeoutError, MemoryError, OSError, ValueError):
                        await self.stop()
                        self.status = "error"
                        raise DocumentError("Privacy Filter initialization failed. Retry or restart in rules-only mode.") from None
                if use_model and self.status == "error":
                    raise DocumentError("Privacy Filter could not initialize. Retry setup or restart in rules-only mode.")
                return await self._guarded(operation, args, timeout)
            except asyncio.CancelledError:
                await self.stop()
                raise
            except TimeoutError:
                await self.stop()
                raise DocumentError("The local worker exceeded its time limit.") from None
            except MemoryError:
                await self.stop()
                raise DocumentError("The local worker exceeded its memory limit.") from None
            except (OSError, ValueError):
                await self.stop()
                raise DocumentError("The local worker stopped before returning a result.") from None

    def state(self):
        return {"status": self.status, "detail": STATUS[self.status], "provider": self.provider,
                "peak_mb": self.peak_mb, "native_network_guard": bool(self.native_network_guard)}


@dataclass
class Document:
    key: str
    number: int
    path: Path
    name: str
    bytes: int
    status: str = "queued"
    kind: str = "Document"
    label: str = ""
    recipient: str = "Unassigned"
    suggested: str = "Unassigned"
    assigned: bool = False
    seconds: float = 0
    total: int = 0
    pages: list = field(default_factory=list)
    error: str = ""
    password: str = field(default="", repr=False)

    def arguments(self):
        return {"path": str(self.path), "password": self.password}

    def summary(self):
        return {"id": self.key, "number": self.number, "name": self.name, "status": self.status,
                "kind": self.kind, "label": self.label, "recipient": self.recipient, "suggested": self.suggested,
                "seconds": round(self.seconds, 2), "total": self.total, "done": len(self.pages), "error": self.error,
                "bytes": self.bytes, "warnings": sum(bool(page["warnings"]) for page in self.pages),
                "reviewed": sum(page["reviewed"] for page in self.pages),
                "findings": sum(len(page["findings"]) for page in self.pages),
                "pending": sum(mark["decision"] == "pending" for page in self.pages for mark in page["findings"])}


@dataclass
class Workspace:
    path: Path
    csrf: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    touched: float = field(default_factory=time.monotonic)
    documents: dict[str, Document] = field(default_factory=dict)
    settings: Settings = field(default_factory=Settings)
    task: asyncio.Task | None = None
    stage: str = ""
    progress: int = 0
    target: int = 0
    message: str = ""
    version: int = 0
    next_number: int = 1
    upload_busy: bool = False
    check: dict | None = None
    downloads: dict = field(default_factory=dict)

    @property
    def busy(self):
        return self.upload_busy or (self.task is not None and not self.task.done())

    def require_idle(self):
        if self.busy:
            raise DocumentError("Wait for the current operation or cancel it first.")

    def new_document(self, key, path, name, length):
        document = Document(key, self.next_number, path, name, length)
        self.next_number += 1
        self.documents[key] = document
        self.invalidate()
        return document

    def invalidate(self):
        self.version += 1
        self.check = None
        self.clear_downloads()

    def clear_downloads(self):
        self.downloads.clear()
        shutil.rmtree(self.path / "exports", ignore_errors=True)

    def require_reviewed(self):
        self.require_idle()
        if not self.documents:
            raise DocumentError("Add and review at least one PDF.")
        if any(doc.status != "ready" for doc in self.documents.values()):
            raise DocumentError("Finish processing or remove documents that failed or were canceled.")
        if any(not page["reviewed"] or any(mark["decision"] == "pending" for mark in page["findings"])
               for doc in self.documents.values() for page in doc.pages):
            raise DocumentError("Decide each redaction and confirm review of every page before exporting.")

    def state(self, worker):
        return {"documents": [doc.summary() for doc in self.documents.values()], "busy": bool(self.busy),
                "stage": self.stage, "progress": self.progress, "target": self.target, "message": self.message,
                "version": self.version, "model": worker.state(), "check": self.check,
                "settings": self.settings.model_dump(), "recipients": self.settings.recipients(),
                "downloads": [info for _, info in self.downloads.values()]}

    async def clear(self):
        if self.task and not self.task.done():
            self.task.cancel()
            with suppress(asyncio.CancelledError):
                await self.task
        self.documents.clear()
        self.check = None
        self.downloads.clear()
        shutil.rmtree(self.path, ignore_errors=True)

    def launch(self, stage, target, coroutine):
        self.require_idle()
        self.stage, self.progress, self.target, self.message = stage, 0, target, ""
        self.task = asyncio.create_task(self._run(coroutine))

    async def _run(self, coroutine):
        try:
            await coroutine()
        except asyncio.CancelledError:
            self.message = "Operation canceled."
            raise
        except DocumentError as error:
            self.message = str(error)
        except Exception:
            self.message = "The operation could not be completed."

    async def scan(self, worker, docs):
        for doc in docs:
            started = time.monotonic()
            previous = doc.pages
            doc.status, doc.error, doc.pages = "processing", "", []
            owners = set()
            try:
                info = await worker.call("inspect", **doc.arguments(), timeout=20)
                doc.total = info["pages"]
                other_pages = sum(len(other.pages) for other in self.documents.values() if other is not doc)
                if other_pages + doc.total > MAX_BATCH_PAGES:
                    raise DocumentError("The batch exceeds the 600-page limit.")
                total_chars = sum(len(p["text"]) for other in self.documents.values() if other is not doc for p in other.pages)
                for index in range(doc.total):
                    remaining = 360 - (time.monotonic() - started)
                    if remaining <= 0:
                        raise DocumentError("Document processing exceeded six minutes.")
                    page = await worker.call("page", **doc.arguments(), index=index, use_model=True,
                                             settings=self.settings.model_dump(), timeout=min(75, remaining))
                    total_chars += len(page["text"])
                    if total_chars > MAX_BATCH_CHARS:
                        raise DocumentError("The batch exceeds the text memory limit. Use a smaller batch.")
                    if len(page["findings"]) > 500:
                        raise DocumentError("A page has over 500 findings. Narrow the custom rules or split the PDF.")
                    if info["repaired"]:
                        page["warnings"].append("The source PDF required repair during parsing. Review the page carefully.")
                    if "page_error" in page:
                        page["warnings"].append(page["page_error"])
                    for mark in page["findings"]:
                        mark.update(id=secrets.token_hex(8), decision="pending")
                        if mark["alias"] in self.settings.recipients() and mark["category"] == "person":
                            owners.add(mark["alias"])
                    if index < len(previous):
                        page["findings"].extend(m for m in previous[index]["findings"] if m["source"] == "Manual")
                    page["reviewed"] = False
                    doc.pages.append(page)
                doc.kind = next((p["type"] for p in doc.pages if p["type"] != "Document"), "Document")
                doc.suggested = "Joint" if owners == {"Person A", "Person B"} else (
                    next(iter(owners)) if len(owners) == 1 else "Unassigned"
                )
                if not doc.assigned:
                    doc.recipient = doc.suggested
                doc.status = "ready"
            except DocumentError as error:
                doc.status, doc.error = ("locked" if "correct password" in str(error) else "failed"), str(error)
                doc.pages = previous
            except asyncio.CancelledError:
                doc.status, doc.pages = "canceled", previous
                raise
            finally:
                doc.seconds = time.monotonic() - started
                self.progress += 1
        failed = sum(doc.status != "ready" for doc in docs)
        self.message = f"{len(docs) - failed} of {len(docs)} documents processed." if failed else "Documents are ready for review."

    def text(self):
        groups = {}
        for doc in self.documents.values():
            groups.setdefault(doc.recipient, []).append(doc)
        count = len(self.documents)
        warnings = sum(bool(page["warnings"]) for doc in self.documents.values() for page in doc.pages)
        chunks = ["HUSHKOI SANITIZED DOCUMENT EXPORT", f"Documents: {count}"]
        divider = "=" * 40
        generated = {}
        for recipient in self.settings.recipients():
            if recipient not in groups:
                continue
            chunks.append(f"{divider}\n{recipient.upper()}\n{divider}")
            for doc in groups[recipient]:
                chunks.append(f"DOCUMENT {doc.number:03} - {doc.label or doc.kind}")
                for index, page in enumerate(doc.pages, 1):
                    chunks.append(f"PAGE {index}\n" + sanitized_page(page, generated))
                    if page["warnings"]:
                        chunks.append("[EXTRACTION OR VISUAL WARNING — REVIEWED]")
        chunks.append(f"{divider}\nPROCESSING REPORT\n{divider}\nDocuments processed: {count}/{count}"
                      f"\nPages with acknowledged warnings: {warnings}\nFailed documents: 0")
        return "\n\n".join(chunks) + "\n"

    async def verify_text(self, worker, text, stamp):
        result = await worker.call("detect", use_model=True, timeout=240, text=text,
                                   settings=self.settings.model_dump())
        self.check = {**result, "stamp": stamp, "version": self.version, "model": worker.status == "ready"}
        self.progress = 1
        self.message = "Final text scan completed."

    async def export(self, worker, mode, dpi, text):
        self.clear_downloads()
        folder = self.path / "exports"
        folder.mkdir(mode=0o700)
        files = {}
        try:
            if mode != "pdf":
                target = folder / "hushkoi-sanitized.txt"
                target.write_text(text, encoding="utf-8")
                files["text"] = (target, {"id": "text", "name": target.name, "bytes": target.stat().st_size})
            if mode != "text":
                total = 0
                for doc in self.documents.values():
                    name = f"document-{doc.number:03}-redacted.pdf"
                    target = folder / name
                    verification = await worker.call("export", **doc.arguments(), target=str(target),
                                                     pages=[approved_boxes(page) for page in doc.pages],
                                                     dpi=dpi, timeout=260)
                    total += verification["bytes"]
                    if total > MAX_EXPORT_BYTES:
                        raise DocumentError("This batch exceeds the export size limit. Lower the DPI or split the batch.")
                    files[doc.key] = (target, {"id": doc.key, "name": name, **verification})
                    self.progress += 1
                archive = folder / "hushkoi-redacted.zip"
                await worker.call("archive", path=str(archive), members=[str(entry[0]) for entry in files.values()], timeout=120)
                files["archive"] = (archive, {"id": "archive", "name": archive.name, "bytes": archive.stat().st_size})
            self.downloads = files
            self.progress = self.target
            self.message = "Verified exports are ready." if mode != "text" else "Sanitized text is ready."
        finally:
            if not self.downloads:
                self.clear_downloads()


def write_archive(path, members):
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_STORED) as archive:
        for member in members:
            info = zipfile.ZipInfo(member.name)
            info.external_attr = 0o600 << 16
            with member.open("rb") as source, archive.open(info, "w") as output:
                shutil.copyfileobj(source, output, 1024 * 1024)
