"""Loopback web application and explicit review/export API."""

import asyncio
from base64 import b64decode
from contextlib import asynccontextmanager, suppress
from hashlib import sha256
from pathlib import Path
import re
import secrets
import tempfile
import time
from typing import Annotated, Literal
from urllib.parse import unquote

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from .detection import CATEGORIES, Settings
from .model import ROOT
from .pdf import DocumentError, approved_boxes
from .samples import SAMPLES, sample
from .service import MAX_BATCH_BYTES, MAX_BYTES, MAX_DOCS, MAX_SESSIONS, SESSION_LIFETIME, Worker, Workspace

STATIC = Path(__file__).parent / "static"
MAX_BODY = 3 * 1024 ** 2
HEADERS = {
    "Cache-Control": "no-store, max-age=0",
    "Pragma": "no-cache",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; "
        "connect-src 'self'; font-src 'self'; base-uri 'none'; form-action 'self'; "
        "frame-ancestors 'none'; object-src 'none'"
    ),
}
COOKIENAME = "hushkoi_session"
MEDIA = {".txt": "text/plain; charset=utf-8", ".pdf": "application/pdf", ".zip": "application/zip"}
Decision = Literal["pending", "approved", "rejected"]
Coordinate = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DocumentChange(Input):
    label: str | None = Field(default=None, max_length=80, pattern=r"^[\w .,&()/-]*$")
    recipient: str | None = Field(default=None, max_length=40)
    direction: Literal["up", "down"] | None = None


class Retry(Input):
    password: str = Field(default="", max_length=512)


class FindingChange(Input):
    decision: Decision | None = None
    box: tuple[Coordinate, Coordinate, Coordinate, Coordinate] | None = None
    boxes: list[tuple[Coordinate, Coordinate, Coordinate, Coordinate]] | None = Field(default=None, max_length=500)
    previous_boxes: list[tuple[Coordinate, Coordinate, Coordinate, Coordinate]] | None = Field(default=None, max_length=500)
    label: str | None = Field(default=None, max_length=80, pattern=r"^[^\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]*$")


class DecisionScope(Input):
    decision: Decision
    page: int | None = Field(default=None, ge=0)
    document: str | None = None
    pending_only: bool = True


class Review(Input):
    acknowledge: Literal[True]


class TextCheck(Input):
    text: str = Field(min_length=1, max_length=1_200_000)


class Export(Input):
    mode: Literal["text", "pdf", "both"]
    dpi: int = Field(default=300, ge=100, le=400)
    text: str = Field(default="", max_length=1_200_000)
    acknowledge: Literal[True]
    acknowledge_concerns: bool = False


class BodyTooLarge(Exception):
    pass


class LocalBoundary:
    def __init__(self, app, authorities):
        self.app = app
        self.authorities = authorities

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = {}
        for key, value in scope["headers"]:
            headers.setdefault(key, []).append(value)
        host = headers.get(b"host", [])
        origin = headers.get(b"origin")
        method = scope["method"]
        write = method not in {"GET", "HEAD"}
        fetch_site = headers.get(b"sec-fetch-site", [b"none"])[0]
        peer = scope.get("client")
        if len(host) != 1 or host[0] not in self.authorities or (peer and peer[0] != "127.0.0.1"):
            await self.reject(scope, receive, send, 403, "Use the loopback address printed at startup.")
            return
        if (fetch_site not in {b"none", b"same-origin"}
                or (origin is not None or write) and origin != [b"http://" + host[0]]):
            await self.reject(scope, receive, send, 403, "Cross-origin requests are blocked.")
            return

        upload = scope["path"] == "/api/upload"
        limit = MAX_BYTES if upload else MAX_BODY
        length = headers.get(b"content-length", [])
        if len(length) > 1 or length and (not length[0].isdigit() or len(length[0]) > 12 or int(length[0]) > limit):
            await self.reject(scope, receive, send, 413, "The request exceeds the upload or input size limit.")
            return
        consumed = 0

        async def bounded_receive():
            nonlocal consumed
            message = await receive()
            consumed += len(message.get("body", b""))
            if consumed > limit:
                raise BodyTooLarge
            return message

        async def secure_send(message):
            if message["type"] == "http.response.start":
                message["headers"] = [*message["headers"], *(
                    (key.lower().encode(), value.encode()) for key, value in HEADERS.items()
                )]
            await send(message)

        await self.app(scope, bounded_receive, secure_send)

    @staticmethod
    async def reject(scope, receive, send, status, detail):
        await JSONResponse({"detail": detail}, status_code=status, headers=HEADERS)(scope, receive, send)


def build_app(port=8765, runtime=None, rules_only=False):
    root = Path(runtime or ROOT / ".local" / "sessions")
    sessions = {}
    worker = Worker(rules_only)

    async def reap():
        while True:
            await asyncio.sleep(45)
            now = time.monotonic()
            for token, session in list(sessions.items()):
                if not session.busy and now - session.touched > SESSION_LIFETIME:
                    sessions.pop(token, None)
                    await session.clear()

    @asynccontextmanager
    async def lifespan(app):
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        cleaner = asyncio.create_task(reap())
        try:
            yield
        finally:
            cleaner.cancel()
            with suppress(asyncio.CancelledError):
                await cleaner
            for session in list(sessions.values()):
                await session.clear()
            sessions.clear()
            await worker.stop()

    app = FastAPI(title="Hushkoi", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.sessions = sessions
    app.state.worker = worker
    app.add_middleware(LocalBoundary, authorities={f"127.0.0.1:{port}".encode(), f"localhost:{port}".encode()})

    @app.exception_handler(DocumentError)
    async def document_error(request, error):
        return JSONResponse({"detail": str(error)}, status_code=409)

    @app.exception_handler(BodyTooLarge)
    async def body_error(request, error):
        return JSONResponse({"detail": "The request exceeds the input size limit."}, status_code=413)

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request, error):
        fields = {".".join(str(part) for part in item["loc"][1:]) for item in error.errors()}
        if fields == {"patterns"}:
            detail = "Check that each custom regular expression is valid and within the size limit."
        else:
            detail = "Some fields contain unsupported or invalid values."
        return JSONResponse({"detail": detail}, status_code=422)

    def access(request, touch=True):
        token = request.cookies.get(COOKIENAME, "")
        session = sessions.get(token)
        if not session:
            raise HTTPException(401, "This local session ended. Reload to start a new workspace.")
        if request.method not in {"GET", "HEAD"} and not secrets.compare_digest(
            request.headers.get("x-hushkoi-csrf", "").encode(), session.csrf.encode()
        ):
            raise HTTPException(403, "The local session could not be verified.")
        if touch:
            session.touched = time.monotonic()
        return session

    def document(session, key):
        doc = session.documents.get(key)
        if doc is None:
            raise HTTPException(404, "Document not found in this session.")
        return doc

    def real_page(doc, index):
        if not 0 <= index < len(doc.pages) or doc.status != "ready":
            raise HTTPException(404, "This page is not available for review.")
        return doc.pages[index]

    def free_slot(session, length=0):
        if len(session.documents) >= MAX_DOCS:
            raise HTTPException(413, f"A batch can hold up to {MAX_DOCS} PDFs.")
        if sum(doc.bytes for doc in session.documents.values()) + length > MAX_BATCH_BYTES:
            raise HTTPException(413, "The batch exceeds its 1 GiB upload limit.")

    @app.get("/")
    async def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/assets/{asset}")
    async def assets(asset: str):
        if asset not in {"app.js", "styles.css", "koi.svg"}:
            raise HTTPException(404)
        return FileResponse(STATIC / asset)

    @app.get("/api/session")
    async def bootstrap(request: Request):
        token = request.cookies.get(COOKIENAME, "")
        session = sessions.get(token)
        if not session:
            if len(sessions) >= MAX_SESSIONS:
                raise HTTPException(429, "All local session slots are in use.")
            token = secrets.token_urlsafe(32)
            session = Workspace(Path(tempfile.mkdtemp(prefix="session-", dir=root)))
            sessions[token] = session
        session.touched = time.monotonic()
        response = JSONResponse({**session.state(worker), "csrf": session.csrf, "categories": CATEGORIES})
        response.set_cookie(COOKIENAME, token, httponly=True, samesite="strict", path="/")
        return response

    @app.get("/api/state")
    async def state(request: Request):
        return access(request, touch=False).state(worker)

    @app.delete("/api/session")
    async def reset(request: Request):
        session = access(request)
        if session.upload_busy:
            raise DocumentError("Wait for the active upload before clearing your workspace.")
        sessions.pop(request.cookies[COOKIENAME], None)
        await session.clear()
        response = Response(status_code=204)
        response.delete_cookie(COOKIENAME)
        return response

    @app.post("/api/upload")
    async def upload(request: Request):
        session = access(request)
        session.require_idle()
        free_slot(session)
        key = secrets.token_hex(12)
        path = session.path / f"{key}.pdf"
        raw_name = unquote(request.headers.get("x-hushkoi-filename", "document.pdf"))
        name = re.sub(r"[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]", "", raw_name.replace("\\", "/").split("/")[-1])[:200]
        length, lead = 0, b""
        session.upload_busy = True
        try:
            async with asyncio.timeout(90):
                with private_file(path) as destination:
                    async for data in request.stream():
                        length += len(data)
                        if length > MAX_BYTES:
                            raise HTTPException(413, "The file exceeds the 64 MiB PDF limit.")
                        free_slot(session, length)
                        if len(lead) < 1024:
                            lead = (lead + data[:1024])[:1024]
                        destination.write(data)
            if not lead.startswith(b"%PDF-"):
                raise HTTPException(415, "Only files with a PDF header are supported.")
        except TimeoutError:
            path.unlink(missing_ok=True)
            raise HTTPException(408, "The upload timed out.") from None
        except BaseException:
            path.unlink(missing_ok=True)
            raise
        finally:
            session.upload_busy = False
        return session.new_document(key, path, name or "document.pdf", length).summary()

    @app.post("/api/demo")
    async def demo(request: Request):
        session = access(request)
        session.require_idle()
        if len(session.documents) + len(SAMPLES) > MAX_DOCS:
            raise HTTPException(413, "Remove documents to make space for the samples.")
        docs = []
        for name, title, person, count in SAMPLES:
            data = sample(title, person, count)
            free_slot(session, len(data))
            key = secrets.token_hex(12)
            path = session.path / f"{key}.pdf"
            with private_file(path) as target:
                target.write(data)
            docs.append(session.new_document(key, path, name, len(data)))
        session.launch("scan", len(docs), lambda: session.scan(worker, docs))
        return [doc.summary() for doc in docs]

    @app.put("/api/settings")
    async def settings(request: Request, body: Settings):
        session = access(request)
        session.require_idle()
        session.settings = body
        for doc in session.documents.values():
            if doc.status == "ready":
                doc.status = "queued"
                for page in doc.pages:
                    page["reviewed"] = False
            if doc.recipient not in body.recipients():
                doc.recipient, doc.assigned = "Unassigned", False
        session.invalidate()
        return session.state(worker)

    @app.post("/api/scan")
    async def scan(request: Request):
        session = access(request)
        session.require_idle()
        docs = [doc for doc in session.documents.values() if doc.status in {"queued", "canceled"}]
        if not docs:
            raise DocumentError("No documents are queued.")
        if worker.status == "error":
            worker.status = "waiting"
        session.invalidate()
        session.launch("scan", len(docs), lambda: session.scan(worker, docs))
        return session.state(worker)

    @app.post("/api/cancel")
    async def cancel(request: Request):
        session = access(request)
        if session.task and not session.task.done():
            session.task.cancel()
            with suppress(asyncio.CancelledError):
                await session.task
            session.message = "Operation canceled."
        return session.state(worker)

    @app.post("/api/documents/{key}/retry")
    async def retry(request: Request, key: str, body: Retry):
        session = access(request)
        session.require_idle()
        doc = document(session, key)
        if doc.status not in {"failed", "locked", "canceled"}:
            raise DocumentError("Only failed, locked, or canceled documents can be retried.")
        if body.password or doc.status == "locked":
            doc.password = body.password
        if worker.status == "error":
            worker.status = "waiting"
        session.invalidate()
        session.launch("scan", 1, lambda: session.scan(worker, [doc]))
        return session.state(worker)

    @app.patch("/api/documents/{key}")
    async def change_document(request: Request, key: str, body: DocumentChange):
        session = access(request)
        session.require_idle()
        doc = document(session, key)
        if body.recipient is not None:
            if body.recipient not in session.settings.recipients():
                raise HTTPException(422, "Unknown anonymous recipient.")
            doc.recipient, doc.assigned = body.recipient, True
        if body.label is not None:
            doc.label = body.label.strip()
        if body.direction is not None:
            keys = list(session.documents)
            a = keys.index(key)
            b = a + (-1 if body.direction == "up" else 1)
            if 0 <= b < len(keys):
                keys[a], keys[b] = keys[b], keys[a]
                session.documents = {item: session.documents[item] for item in keys}
        session.invalidate()
        return session.state(worker)

    @app.delete("/api/documents/{key}")
    async def remove_document(request: Request, key: str):
        session = access(request)
        session.require_idle()
        doc = document(session, key)
        doc.path.unlink(missing_ok=True)
        del session.documents[key]
        session.invalidate()
        return session.state(worker)

    @app.get("/api/documents/{key}/pages/{index}")
    async def read_page(request: Request, key: str, index: int):
        page = real_page(document(access(request), key), index)
        return {k: v for k, v in page.items() if k != "spans"}

    @app.get("/api/documents/{key}/pages/{index}/image")
    async def preview(request: Request, key: str, index: int, after: bool = False):
        session = access(request)
        session.require_idle()
        doc = document(session, key)
        page = real_page(doc, index)
        boxes = approved_boxes(page) if after else []
        version = session.version
        data = await worker.call("preview", **doc.arguments(), index=index, boxes=boxes, timeout=40)
        if session.version != version:
            raise DocumentError("The page changed. Reload this preview.")
        return Response(b64decode(data), media_type="image/png")

    @app.patch("/api/documents/{key}/pages/{index}/findings/{item}")
    async def finding(request: Request, key: str, index: int, item: str, body: FindingChange):
        session = access(request)
        session.require_idle()
        page = real_page(document(session, key), index)
        target = next((mark for mark in page["findings"] if mark["id"] == item), None)
        if item != "manual" and not target:
            raise HTTPException(404, "Redaction region not found.")
        if target and target["source"] != "Manual" and (body.box is not None or body.label is not None):
            raise HTTPException(422, "Edit suggested rectangles individually.")
        boxes = [body.box] if body.box is not None else body.boxes
        if body.boxes is not None:
            if not target or body.box is not None:
                raise HTTPException(422, "Edit rectangles on an existing finding.")
            if body.previous_boxes != [tuple(box) for box in target["boxes"]]:
                raise HTTPException(409, "These rectangles changed. Reload the page preview and try again.")
        for x0, y0, x1, y1 in boxes or []:
            if x1 - x0 < .002 or y1 - y0 < .002:
                raise HTTPException(422, "Draw a larger, valid redaction region.")
        if boxes is not None:
            if not target:
                if len(page["findings"]) >= 500:
                    raise HTTPException(422, "This page is at its limit of 500 redaction regions.")
                target = {"id": secrets.token_hex(8), "value": "", "label": "", "category": "manual",
                          "source": "Manual", "start": None, "end": None, "alias": "", "decision": "approved"}
                page["findings"].append(target)
            if not boxes:
                page["findings"].remove(target)
                page["reviewed"] = False
                session.invalidate()
                return None
            target["boxes"] = boxes
        if target is None:
            raise HTTPException(422, "A manual redaction requires a region.")
        if body.label is not None:
            target["label"] = body.label.strip()
        if body.decision is not None:
            target["decision"] = body.decision
        if boxes is not None or body.decision is not None:
            page["reviewed"] = False
            session.invalidate()
        return target

    @app.delete("/api/documents/{key}/pages/{index}/findings/{item}")
    async def delete_finding(request: Request, key: str, index: int, item: str):
        session = access(request)
        session.require_idle()
        page = real_page(document(session, key), index)
        target = next((mark for mark in page["findings"] if mark["id"] == item), None)
        if target is None:
            raise HTTPException(404, "Redaction finding not found.")
        page["findings"].remove(target)
        page["reviewed"] = False
        session.invalidate()
        return Response(status_code=204)

    @app.post("/api/decisions")
    async def decisions(request: Request, body: DecisionScope):
        session = access(request)
        session.require_idle()
        docs = [document(session, body.document)] if body.document else session.documents.values()
        for doc in docs:
            if doc.status != "ready":
                continue
            pages = doc.pages if body.page is None else [real_page(doc, body.page)]
            for page in pages:
                for mark in page["findings"]:
                    if not body.pending_only or mark["decision"] == "pending":
                        mark["decision"] = body.decision
                        page["reviewed"] = False
        session.invalidate()
        return session.state(worker)

    @app.post("/api/documents/{key}/pages/{index}/review")
    async def page_review(request: Request, key: str, index: int, body: Review):
        session = access(request)
        session.require_idle()
        page = real_page(document(session, key), index)
        if any(mark["decision"] == "pending" for mark in page["findings"]):
            raise DocumentError("Choose Redact or Keep visible for the remaining suggestions on this page.")
        page["reviewed"] = True
        session.invalidate()
        return session.state(worker)

    @app.post("/api/review")
    async def batch_review(request: Request, body: Review):
        session = access(request)
        session.require_idle()
        pages = [page for doc in session.documents.values() if doc.status == "ready" for page in doc.pages]
        if any(mark["decision"] == "pending" for page in pages for mark in page["findings"]):
            raise DocumentError("Choose Redact or Keep visible for all remaining suggestions before confirming review.")
        for page in pages:
            page["reviewed"] = True
        session.invalidate()
        return session.state(worker)

    @app.get("/api/text")
    async def draft(request: Request):
        session = access(request)
        session.require_reviewed()
        return {"text": session.text(), "version": session.version}

    @app.post("/api/check")
    async def check_text(request: Request, body: TextCheck):
        session = access(request)
        session.require_reviewed()
        text = valid_text(body.text)
        session.check = None
        stamp = sha256(text.encode()).hexdigest()
        session.launch("check", 1, lambda: session.verify_text(worker, text, stamp))
        return session.state(worker)

    @app.post("/api/export")
    async def export(request: Request, body: Export):
        session = access(request)
        session.require_reviewed()
        text = ""
        if body.mode != "pdf":
            text = valid_text(body.text)
            check = session.check
            if (not check or check["version"] != session.version or check["stamp"] != sha256(text.encode()).hexdigest()):
                raise DocumentError("Run the final scan on the current text before exporting.")
            if any(hit["source"] == "Identity" for hit in check["hits"]):
                raise DocumentError("Remove actual identity mappings from the text and scan it again.")
            if (check["hits"] or check["warnings"]) and not body.acknowledge_concerns:
                raise DocumentError("Review the final scan findings and explicitly acknowledge them.")
        count = len(session.documents) if body.mode != "text" else 1
        session.launch("export", count, lambda: session.export(worker, body.mode, body.dpi, text))
        return session.state(worker)

    @app.get("/api/downloads/{item}")
    async def download(request: Request, item: str):
        session = access(request)
        if item not in session.downloads:
            raise HTTPException(404, "This export is no longer available.")
        path, info = session.downloads[item]
        source = path.open("rb")

        def blocks():
            with source:
                while data := source.read(256 * 1024):
                    yield data
        return StreamingResponse(blocks(), media_type=MEDIA[path.suffix], headers={
            "Content-Disposition": f'attachment; filename="{info["name"]}"',
            "Content-Length": str(info["bytes"]),
        })

    return app


def private_file(path):
    import os
    return os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb")


def valid_text(text):
    try:
        text.encode("utf-8", errors="strict")
    except UnicodeEncodeError:
        raise HTTPException(422, "The text contains invalid Unicode.") from None
    if not text.strip() or "\x00" in text:
        raise HTTPException(422, "A valid UTF-8 text draft is required.")
    return text
