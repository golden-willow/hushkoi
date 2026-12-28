from io import BytesIO
import os
import time
from urllib.parse import quote
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from PIL import Image
import pymupdf as fitz
from pypdf import PdfReader

from hushkoi.app import build_app
from hushkoi.model import installed
from hushkoi.samples import sample

ORIGIN = "http://127.0.0.1:8765"


def create_client(app):
    return TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 49000))


def session(client):
    response = client.get("/api/session")
    assert response.status_code == 200
    client.headers.update({"Origin": ORIGIN, "X-Hushkoi-CSRF": response.json()["csrf"]})
    return response


def complete(client, limit=100):
    deadline = time.monotonic() + limit
    while time.monotonic() < deadline:
        state = client.get("/api/state").json()
        if not state["busy"]:
            return state
        time.sleep(.04)
    pytest.fail("Local job exceeded the test timeout.")


def post(client, path, body=None):
    response = client.post(path, json=body)
    assert response.status_code == 200, response.text
    return response.json()


def upload(client, data, name="synthetic.pdf"):
    response = client.post("/api/upload", content=data,
                           headers={"x-hushkoi-filename": quote(name), "content-type": "application/pdf"})
    assert response.is_success, response.text
    return response.json()["id"]


def verify_all(client):
    post(client, "/api/decisions", {"decision": "approved"})
    post(client, "/api/review", {"acknowledge": True})


def test_manual_region_name_stays_in_the_workspace(tmp_path):
    with create_client(build_app(runtime=tmp_path, rules_only=True)) as client:
        settings = session(client).json()["settings"]
        key = upload(client, sample())
        post(client, "/api/scan")
        assert complete(client)["documents"][0]["status"] == "ready"
        page = f"/api/documents/{key}/pages/0"
        box = [.38, .27, .62, .34]
        created = client.patch(f"{page}/findings/manual", json={"box": box}).raise_for_status().json()
        region = f"{page}/findings/{created['id']}"
        assert created["decision"] == "approved"
        verify_all(client)
        version = client.get("/api/state").json()["version"]

        name = "Mailing block — reviewer note"
        renamed = client.patch(region, json={"label": f" {name} "}).raise_for_status().json()
        assert renamed["label"] == name
        assert renamed["boxes"] == [box]
        assert renamed["decision"] == created["decision"]
        assert client.get("/api/state").json()["version"] == version
        assert client.get(page).json()["reviewed"]
        assert name not in client.get("/api/text").raise_for_status().json()["text"]

        client.put("/api/settings", json=settings).raise_for_status()
        post(client, "/api/scan")
        assert complete(client)["documents"][0]["status"] == "ready"
        saved = next(mark for mark in client.get(page).json()["findings"] if mark["id"] == created["id"])
        assert saved["label"] == name


def test_suggested_rectangles_can_be_edited_removed_and_reset(tmp_path):
    with create_client(build_app(runtime=tmp_path, rules_only=True)) as client:
        session(client)
        key = upload(client, sample(pages=2))
        post(client, "/api/scan")
        assert complete(client)["documents"][0]["status"] == "ready"
        page = f"/api/documents/{key}/pages/0"
        mark = client.get(page).json()["findings"][0]
        finding = f"{page}/findings/{mark['id']}"
        boxes = [[.1, .2, .3, .4], [.4, .5, .6, .7]]
        verify_all(client)
        client.patch(finding, json={"boxes": boxes, "previous_boxes": mark["boxes"]}).raise_for_status()
        assert not client.get(page).json()["reviewed"]
        assert client.patch(finding, json={"boxes": [boxes[0]], "previous_boxes": mark["boxes"]}).status_code == 409
        result = client.patch(finding, json={"boxes": [boxes[1]], "previous_boxes": boxes}).raise_for_status().json()
        assert result["boxes"] == [boxes[1]]
        post(client, "/api/decisions", {"decision": "pending", "document": key, "page": 0, "pending_only": False})
        assert all(item["decision"] == "pending" for item in client.get(page).json()["findings"])
        assert client.get(f"/api/documents/{key}/pages/1").json()["reviewed"]
        client.delete(finding).raise_for_status()
        assert all(item["id"] != mark["id"] for item in client.get(page).json()["findings"])


def test_live_preview_masks_decisions_in_the_image(tmp_path):
    with create_client(build_app(runtime=tmp_path, rules_only=True)) as client:
        session(client)
        key = upload(client, sample())
        post(client, "/api/scan")
        assert complete(client)["documents"][0]["status"] == "ready"
        page = f"/api/documents/{key}/pages/0"
        mark = next(mark for mark in client.get(page).json()["findings"] if mark["category"] == "account")

        def preview():
            data = client.get(f"{page}/image", params={"after": 1}).raise_for_status().content
            return Image.open(BytesIO(data)).convert("RGB")

        original = preview()
        x0, y0, x1, y1 = mark["boxes"][0]
        pixels = (round(x0 * original.width), round(y0 * original.height),
                  round(x1 * original.width), round(y1 * original.height))
        assert original.crop(pixels).getbbox() is not None

        finding = f"{page}/findings/{mark['id']}"
        client.patch(finding, json={"decision": "approved"}).raise_for_status()
        assert preview().crop(pixels).getbbox() is None

        client.patch(finding, json={"decision": "rejected"}).raise_for_status()
        assert preview().tobytes() == original.tobytes()


def test_twenty_document_both_export_identity_grouping_order_and_cleanup(tmp_path):
    root = tmp_path / "session"
    app = build_app(runtime=root, rules_only=True)
    with create_client(app) as client:
        boot = session(client)
        assert "no-store" in boot.headers["cache-control"]
        settings = boot.json()["settings"]
        settings["aliases"] = [
            {"label": "Person A", "kind": "person", "values": ["Avery Linden", "A. Linden"]},
            {"label": "Person B", "kind": "person", "values": ["Morgan Vale"]},
            {"label": "Institution A", "kind": "institution", "values": ["CYPRESS CREDIT UNION"]},
        ]
        assert client.put("/api/settings", json=settings).is_success
        originals = [
            sample(name="Avery Linden", pages=2), sample("1099-INT", "Morgan Vale"),
            sample(name="A. Linden"), sample(name="Avery Linden"),
        ]
        keys = [upload(client, originals[i % len(originals)], "../../fictional-name.pdf")
                for i in range(20)]
        assert all(path.stat().st_mode & 0o077 == 0 for path in root.glob("session-*/*.pdf"))
        post(client, "/api/scan")
        state = complete(client)
        assert len(state["documents"]) == 20
        assert all(doc["status"] == "ready" and doc["seconds"] >= 0 for doc in state["documents"]), state["message"]
        assert state["documents"][0]["suggested"] == "Person A"
        assert state["documents"][1]["suggested"] == "Person B"
        assert state["documents"][0]["name"] == "fictional-name.pdf"
        assert client.get("/api/text").status_code == 409
        assert client.post("/api/export", json={"mode": "pdf", "acknowledge": True}).status_code == 409
        first, last = keys[0], keys[-1]
        assert client.patch(f"/api/documents/{last}", json={"recipient": "Joint", "label": "Reviewed example"}).is_success
        assert client.patch(f"/api/documents/{first}", json={"direction": "down"}).is_success
        page = client.get(f"/api/documents/{first}/pages/0")
        assert page.is_success and "spans" not in page.json()
        assert page.json()["method"] == "PDF text"
        assert client.get(f"/api/documents/{first}/pages/0/image").headers["content-type"] == "image/png"
        verify_all(client)
        text = client.get("/api/text").json()["text"]
        assert all(name not in text for name in ["Avery Linden", "A. Linden", "Morgan Vale", "fictional-name.pdf",
                                                 "000782519436", "CYPRESS CREDIT UNION"])
        assert all(value in text for value in ["PERSON A", "PERSON B", "JOINT", "[INSTITUTION A]", "PAGE 2",
                                               "$12,450.00", "DOCUMENT 020 - Reviewed example", "20/20"])
        with_value = text + "\nAvery Linden"
        post(client, "/api/check", {"text": with_value})
        check = complete(client)["check"]
        assert any(hit["source"] == "Identity" for hit in check["hits"])
        assert client.post("/api/export", json={"mode": "text", "text": with_value, "acknowledge": True,
                                                "acknowledge_concerns": True}).status_code == 409
        edited = text + "\nReviewed fictional example.\n"
        post(client, "/api/check", {"text": edited})
        assert complete(client)["check"]
        assert client.post("/api/export", json={"mode": "text", "text": edited + "stale", "acknowledge": True,
                                                "acknowledge_concerns": True}).status_code == 409
        post(client, "/api/export", {"mode": "both", "dpi": 100, "text": edited,
                                      "acknowledge": True, "acknowledge_concerns": True})
        finished = complete(client)
        assert len(finished["downloads"]) == 22, finished["message"]
        assert client.get("/api/downloads/text").text == edited
        data = client.get(f"/api/downloads/{first}")
        assert "document-001-redacted.pdf" in data.headers["content-disposition"]
        pdf = PdfReader(BytesIO(data.content))
        assert len(pdf.pages) == 2 and not pdf.pages[0].extract_text()
        assert data.headers["cache-control"].startswith("no-store")
        with ZipFile(BytesIO(client.get("/api/downloads/archive").content)) as archive:
            assert len(archive.namelist()) == 21
            assert all("/" not in member for member in archive.namelist())
            assert archive.read("hushkoi-sanitized.txt").decode() == edited
        isolated = create_client(app)
        session(isolated)
        assert isolated.get(f"/api/documents/{first}/pages/0").status_code == 404
        assert isolated.get(f"/api/downloads/{first}").status_code == 404
        assert client.delete("/api/session").status_code == 204
        assert not list(root.glob("session-*/*.pdf"))
        assert not list(root.glob("session-*/exports/*.zip"))
    assert not list(root.iterdir())


def test_loopback_origin_csrf_limits_and_no_cache(tmp_path):
    app = build_app(runtime=tmp_path, rules_only=True)
    with create_client(app) as client:
        assert client.get("/api/state").status_code == 401
        assert client.get("/", headers={"Host": "example.invalid:8765"}).status_code == 403
        assert client.get("/", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
        assert client.get("/", headers={"Origin": "http://127.0.0.1:9999"}).status_code == 403
        bootstrap = session(client)
        assert "HttpOnly" in bootstrap.headers["set-cookie"] and "samesite=strict" in bootstrap.headers["set-cookie"].lower()
        page = client.get("/")
        assert "connect-src 'self'" in page.headers["content-security-policy"]
        assert "access-control-allow-origin" not in page.headers
        assert "https://" not in page.text
        assert client.post("/api/demo", headers={"X-Hushkoi-CSRF": "other"}).status_code == 403
        assert client.post("/api/demo", headers={"Origin": "http://example.invalid"}).status_code == 403
        assert client.options("/api/demo", headers={"Origin": "http://example.invalid"}).status_code == 403
        assert client.post("/api/upload", content=b"bad").status_code == 415
        assert client.post("/api/upload", content=b"%PDF-", headers={"Content-Length": str(70 * 1024 ** 2)}).status_code == 413
        assert not list(tmp_path.glob("session-*/*.pdf"))
    with TestClient(app, base_url=ORIGIN, client=("192.0.2.1", 10)) as remote:
        assert remote.get("/").status_code == 403


def test_cancel_locked_failure_retry_and_clean_shutdown(tmp_path):
    app = build_app(runtime=tmp_path, rules_only=True)
    with create_client(app) as client:
        session(client)
        valid = upload(client, sample(pages=3))
        failed = upload(client, b"%PDF-1.7\ninvalid synthetic file")
        with fitz.open(stream=sample(), filetype="pdf") as pdf:
            locked = upload(client, pdf.tobytes(encryption=fitz.PDF_ENCRYPT_AES_256,
                                                user_pw="fictional", owner_pw="fictional-owner"))
        post(client, "/api/scan")
        post(client, "/api/cancel")
        complete(client)
        assert any(doc["status"] in {"queued", "canceled"} for doc in client.get("/api/state").json()["documents"])
        post(client, "/api/scan")
        state = complete(client)
        assert [doc["status"] for doc in state["documents"]] == ["ready", "failed", "locked"]
        for key in [failed, locked]:
            assert client.get(f"/api/documents/{key}/pages/0").status_code == 404
        post(client, f"/api/documents/{failed}/retry", {})
        assert complete(client)["documents"][1]["status"] == "failed"
        post(client, f"/api/documents/{locked}/retry", {"password": "fictional"})
        assert complete(client)["documents"][2]["status"] == "ready"
        assert client.delete(f"/api/documents/{failed}").is_success
        verify_all(client)
        post(client, "/api/export", {"mode": "pdf", "acknowledge": True, "dpi": 100})
        assert complete(client)["downloads"]
        assert client.get(f"/api/downloads/{valid}").is_success
    assert not list(tmp_path.iterdir())


@pytest.mark.skipif(not installed() or os.getenv("HUSHKOI_TEST_MODEL") != "1",
                    reason="Run with HUSHKOI_TEST_MODEL=1 after installing the model")
def test_real_model_worker_can_run_twice_offline(tmp_path):
    app = build_app(runtime=tmp_path)
    with create_client(app) as client:
        session(client)
        post(client, "/api/demo")
        state = complete(client, 140)
        assert state["model"]["status"] == "ready", state["message"]
        assert all(doc["status"] == "ready" for doc in state["documents"])
        process = app.state.worker.process.pid
        verify_all(client)
        text = client.get("/api/text").json()["text"]
        assert "Avery Linden" not in text
        post(client, "/api/check", {"text": text + "\nMy name is Robin Westridge.\n"})
        result = complete(client, 140)["check"]
        assert result["model"] and any(hit["value"] == "Robin Westridge" for hit in result["hits"])
        assert app.state.worker.process.pid == process
        assert app.state.worker.peak_mb > 0


def test_worker_has_python_network_guard():
    from hushkoi.worker import deny_network
    for event in ["socket.connect", "socket.getaddrinfo", "socket.gethostbyname", "socket.sendto"]:
        with pytest.raises(PermissionError):
            deny_network(event, ())
