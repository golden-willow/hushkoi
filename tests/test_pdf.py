from io import BytesIO
import shutil

import pymupdf as fitz
import pytest
from PIL import Image, ImageDraw
from pypdf import PdfReader
import qrcode

from hushkoi.detection import Settings
from hushkoi.pdf import VISION, approved_boxes, export_pdf, extract_page, open_pdf, sanitized_page

PRIVATE = "Avery Linden"
ACCOUNT = "000782519436"
MONEY = "$12,450.00"


def ordinary(doc):
    page = doc.new_page(width=450, height=560)
    page.insert_text((70, 90), "Employee name: Avery Linden", fontsize=14)
    page.insert_text((70, 130), "Account number:", fontsize=14)
    page.insert_text((70, 155), ACCOUNT, fontsize=14)
    page.insert_text((70, 225), f"Box 1 - Wages: {MONEY}", fontsize=15)
    return page


def review(page, settings=None):
    result = extract_page(page, settings or Settings(), None)
    for mark in result["findings"]:
        mark["decision"] = "approved"
    return result


def independently_verify(path, width, height, masks):
    pdf = PdfReader(path)
    assert len(pdf.pages) >= 1
    page = pdf.pages[0]
    assert not page.extract_text()
    assert not pdf.attachments
    assert not pdf.get_fields()
    assert "/Annots" not in page
    assert "/Names" not in pdf.root_object
    assert "/OpenAction" not in pdf.root_object
    assert "/AcroForm" not in pdf.root_object
    assert not pdf.metadata
    assert not getattr(pdf, "xmp_metadata", None)
    assert len(page.images) == 1
    image = Image.open(BytesIO(page.images[0].data)).convert("RGB")
    for x0, y0, x1, y1 in masks:
        shape = (round(x0 * image.width), round(y0 * image.height), round(x1 * image.width), round(y1 * image.height))
        assert image.crop(shape).getbbox() is None
    assert round(float(page.mediabox.width)) == round(width)
    assert round(float(page.mediabox.height)) == round(height)
    return image


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_rotated_and_cropped_pixel_removal(tmp_path, rotation):
    source, target = tmp_path / "source.pdf", tmp_path / "redacted.pdf"
    with fitz.open() as doc:
        page = ordinary(doc)
        page.set_cropbox(fitz.Rect(36, 22, 415, 528))
        page.set_rotation(rotation)
        doc.save(source)
    with fitz.open(source) as doc:
        page = doc[0]
        analyzed = review(page)
        width, height = page.rect.br
        original = page.get_pixmap(dpi=200, annots=False)
        assert ACCOUNT in analyzed["text"]
        assert [finding["category"] for finding in analyzed["findings"]] == ["person", "account"]
        redacted = sanitized_page(analyzed, {})
        assert PRIVATE not in redacted and ACCOUNT not in redacted
        assert MONEY in redacted
        # Find the sensitive word directly from the source engine, independently
        # of Hushkoi's extracted glyphs or suggested box construction.
        word = page.search_for(ACCOUNT)[0] * page.rotation_matrix
        truly_sensitive = [word.x0 / width, word.y0 / height, word.x1 / width, word.y1 / height]
        preserve = page.search_for(MONEY)[0] * page.rotation_matrix
    boxes = approved_boxes(analyzed)
    assert export_pdf(source, "", target, [boxes], 200)["regions"] == 2
    extracted = independently_verify(target, width, height, [truly_sensitive])
    before = Image.frombytes("RGB", extracted.size, original.samples)
    money = (round(preserve.x0 / width * extracted.width), round(preserve.y0 / height * extracted.height),
             round(preserve.x1 / width * extracted.width), round(preserve.y1 / height * extracted.height))
    assert before.crop(money).tobytes() == extracted.crop(money).tobytes()
    assert min(before.crop(money).getextrema()[0]) < 100


def test_manual_redaction_masks_overlapping_text_and_image_only_marks(tmp_path):
    source, target = tmp_path / "source.pdf", tmp_path / "redacted.pdf"
    with fitz.open() as doc:
        page = ordinary(doc)
        page.insert_text((75, 300), "Violet phrase", fontsize=15)
        page.draw_rect((75, 350, 110, 400), fill=(.85, .4, .4))
        doc.save(source)
    with fitz.open(source) as doc:
        p = doc[0]
        state = review(p)
        phrase = p.search_for("Violet phrase")[0]
        x, y = p.rect.br
        textmask = [phrase.x0 / x, phrase.y0 / y, phrase.x1 / x, phrase.y1 / y]
        visual = [70 / x, 345 / y, 115 / x, 405 / y]
    state["findings"].extend({"category": "manual", "start": None, "end": None,
                              "decision": "approved", "boxes": [region]} for region in [textmask, visual])
    sanitized = sanitized_page(state, {})
    assert "Violet" not in sanitized and "phrase" not in sanitized
    assert "[VISUAL REDACTION" in sanitized
    export_pdf(source, "", target, [approved_boxes(state)], 150)
    independently_verify(target, x, y, [textmask, visual])


def test_no_hidden_text_metadata_revision_attachments_or_forms_survive(tmp_path):
    source, target = tmp_path / "source.pdf", tmp_path / "redacted.pdf"
    secret = "FICTIONAL-DISALLOWED-CONTENT"
    writer = fitz.open()
    page = ordinary(writer)
    page.insert_text((100, 285), secret, render_mode=3)
    page.add_text_annot((100, 320), secret)
    field = fitz.Widget()
    field.field_name = "Hidden widget"
    field.field_value = secret
    field.field_type = fitz.PDF_WIDGET_TYPE_TEXT
    field.field_flags = 0
    field.rect = fitz.Rect(85, 335, 85, 335) + (0, 0, 190, 22)
    page.add_widget(field)
    page.insert_link({"kind": fitz.LINK_URI, "from": fitz.Rect(350, 20, 420, 40), "uri": "https://example.invalid/"})
    writer.embfile_add("secret-attachment.txt", secret.encode())
    writer.set_metadata({"author": secret, "title": secret})
    writer.save(source)
    writer.close()
    with fitz.open(source) as revision:
        revision.set_metadata({"author": secret + "-REVISION"})
        revision.saveIncr()
    assert PdfReader(source).attachments
    with fitz.open(source) as doc:
        p = doc[0]
        state = review(p)
        assert any("Invisible" in warning for warning in state["warnings"])
        assert secret not in state["text"]
        x, y = p.rect.br
    widget_region = [80 / x, 331 / y, 278 / x, 362 / y]
    export_pdf(source, "", target, [approved_boxes(state) + [widget_region]], 150)
    independently_verify(target, x, y, [widget_region])
    assert secret.encode() not in target.read_bytes()


def make_scan(path, mixed=False):
    scan = Image.new("RGB", (1400, 1200), "white")
    from PIL import ImageFont
    font = ImageFont.load_default(size=54)
    draw = ImageDraw.Draw(scan)
    draw.text((60, 110), "Employee name: Avery Linden", font=font, fill="black")
    draw.text((60, 220), "Account number: 000782519436", font=font, fill="black")
    draw.text((60, 330), "Wages: $12,450.00", font=font, fill="black")
    barcode = qrcode.make("https://example.invalid/fictional-private")
    scan.paste(barcode.convert("RGB"), (800, 540))
    encoded = BytesIO()
    scan.save(encoded, "PNG")
    with fitz.open() as doc:
        page = doc.new_page(width=700, height=650)
        page.insert_image((0, 30, 700, 630), stream=encoded.getvalue())
        if mixed:
            page.insert_text((30, 25), "Native headline remaining in the mixed document")
        doc.save(path)


@pytest.mark.parametrize("mixed", [True, False])
def test_scanned_and_mixed_pdf_with_barcode(tmp_path, mixed):
    path = tmp_path / "scan.pdf"
    make_scan(path, mixed)
    with fitz.open(path) as doc:
        state = review(doc[0])
    if not VISION.is_file() and not shutil.which("tesseract"):
        pytest.skip("Local OCR helper is not installed")
    assert PRIVATE in state["text"] and ACCOUNT in state["text"]
    if mixed:
        assert "Native headline" in state["text"]
        assert state["method"] == "Mixed text and OCR"
    else:
        assert state["method"] == "Local OCR"
    if VISION.is_file():
        codes = [mark for mark in state["findings"] if mark["category"] == "qr"]
        assert codes and not codes[0]["value"]
    else:
        assert "Automatic barcode scanning" in " ".join(state["warnings"])


def test_password_protected_documents(tmp_path):
    path = tmp_path / "locked.pdf"
    with fitz.open() as doc:
        ordinary(doc)
        doc.save(path, encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="fictional-password",
                 owner_pw="fictional-owner")
    with pytest.raises(Exception, match="correct password"):
        open_pdf(path, "wrong")
    with open_pdf(path, "fictional-password") as doc:
        assert PRIVATE in doc[0].get_text()
