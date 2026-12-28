"""Coordinate-aware extraction and image-only PDF export."""

from dataclasses import asdict
from hashlib import sha256
from io import BytesIO
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import time

import pymupdf as fitz
from PIL import Image, ImageDraw

from .detection import detect, document_type, norm, PLACEHOLDERS
from .model import ROOT

MAX_PAGES = 160
MAX_PAGE_CHARS = 32_000
MAX_PIXELS = 18_000_000
MAX_PDF_BYTES = 120 * 1024 * 1024
VISION = ROOT / ".local" / "bin" / "hushkoi-vision"


class DocumentError(Exception):
    """An error message safe to show to the local user."""


def open_pdf(path, password):
    try:
        pdf = fitz.open(path, filetype="pdf")
        if not pdf.is_pdf or not pdf.page_count:
            raise DocumentError("The file has no readable PDF pages.")
        if pdf.needs_pass and not (password and pdf.authenticate(password)):
            raise DocumentError("This PDF requires its correct password.")
        if pdf.page_count > MAX_PAGES:
            raise DocumentError(f"This PDF exceeds the {MAX_PAGES}-page limit.")
        return pdf
    except DocumentError:
        if "pdf" in locals():
            pdf.close()
        raise
    except Exception:
        raise DocumentError("This PDF is damaged or could not be opened.") from None


def page_dimensions(page, dpi):
    width, height = page.rect.br
    factor = dpi / 72
    if min(width, height) <= 0 or max(width, height) > 14_400:
        raise DocumentError("The PDF page has unsupported dimensions.")
    if math.ceil(width * factor) * math.ceil(height * factor) > MAX_PIXELS:
        raise DocumentError("The page exceeds the raster limit. Lower the PDF export resolution.")
    return width, height


def page_pixels(page, dpi):
    page_dimensions(page, dpi)
    # A freshly rendered, RGB-only view of the visible crop. Do not embed source objects.
    return page.get_pixmap(dpi=dpi, colorspace=fitz.csRGB, alpha=False, annots=False)


def clamp(value):
    return max(0.0, min(1.0, value))


def normalized(rect, page):
    bounding = fitz.Rect(rect) * page.rotation_matrix
    width, height = page.rect.br
    return [clamp(bounding.x0 / width), clamp(bounding.y0 / height),
            clamp(bounding.x1 / width), clamp(bounding.y1 / height)]


def union(boxes):
    return [min(box[0] for box in boxes), min(box[1] for box in boxes),
            max(box[2] for box in boxes), max(box[3] for box in boxes)]


def intersection(a, b):
    return max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))


def area(box):
    return (box[2] - box[0]) * (box[3] - box[1])


def contains(a, b, threshold=0.5):
    return intersection(a, b) > area(b) * threshold


def clipped_box(box, padding_x, padding_y):
    return [clamp(box[0] - padding_x), clamp(box[1] - padding_y),
            clamp(box[2] + padding_x), clamp(box[3] + padding_y)]


def direct_lines(page):
    raw = page.get_text("rawdict", flags=fitz.TEXTFLAGS_RAWDICT & ~fitz.TEXT_PRESERVE_IMAGES)
    lines = []
    count = 0
    for block in raw["blocks"]:
        for line in block.get("lines", []):
            chars = []
            boxes = []
            for span in line["spans"]:
                for char in span["chars"]:
                    box = normalized(char["bbox"], page)
                    if box[0] >= box[2] or box[1] >= box[3]:
                        continue
                    for value in char["c"]:
                        chars.append(value)
                        boxes.append([round(coordinate, 7) for coordinate in box])
            if chars and "".join(chars).strip():
                count += len(chars)
                if count > MAX_PAGE_CHARS:
                    raise DocumentError("The extracted page text exceeds the review limit.")
                lines.append({"text": "".join(chars), "box": union(boxes), "glyphs": boxes, "score": 1})
    return lines


def tesseract_ocr(image):
    executable = shutil.which("tesseract")
    if not executable:
        raise DocumentError("Local OCR is unavailable.")
    result = subprocess.run([executable, "stdin", "stdout", "-l", "eng", "tsv"],
                            input=image.tobytes("png"), capture_output=True, timeout=45, check=True)
    rows = {}
    for row in result.stdout.decode("utf-8", errors="replace").splitlines()[1:]:
        fields = row.split("\t", 11)
        if len(fields) != 12 or not fields[-1].strip() or fields[0] != "5":
            continue
        x, y, w, h = map(int, fields[6:10])
        box = [x / image.width, y / image.height, (x + w) / image.width, (y + h) / image.height]
        rows.setdefault(tuple(fields[1:5]), []).append((fields[-1], box, float(fields[10]) / 100))
    lines = []
    for words in rows.values():
        text, glyphs = [], []
        for value, box, _ in words:
            if text:
                text.append(" ")
                glyphs.append(None)
            text.extend(value)
            glyphs.extend([box] * len(value))
        lines.append({"text": "".join(text), "box": union([word[1] for word in words]),
                      "glyphs": glyphs, "score": min(word[2] for word in words)})
    return lines, []


def local_vision(page, needs_text):
    if VISION.is_file():
        image = page_pixels(page, 160 if needs_text else 120)
        args = [str(VISION), "--text"] if needs_text else [str(VISION)]
        result = subprocess.run(args, input=image.tobytes("png"), capture_output=True, timeout=45, check=True)
        observations = json.loads(result.stdout)
        return observations["lines"], observations["codes"]
    return tesseract_ocr(page_pixels(page, 180)) if needs_text else ([], [])


def layout(lines, page, rotated):
    # Horizontal pages use a visual row order. Rotated native text retains its
    # unrotated extraction order before geometry is mapped to the displayed page.
    gap = 3 / page.rect.height
    if not rotated:
        lines.sort(key=lambda line: (line["box"][1], line["box"][0]))
    rows = []
    for line in lines:
        box = line["box"]
        glyphs = line.get("glyphs")
        if glyphs is None or len(glyphs) != len(line["text"]):
            glyphs = [box] * len(line["text"])
        line["glyphs"] = glyphs
        if not rotated and rows and abs(rows[-1][0]["box"][1] - box[1]) < gap:
            rows[-1].append(line)
        else:
            rows.append([line])
    output, spans = [], []
    length = 0
    for row in rows:
        if not rotated:
            row.sort(key=lambda line: line["box"][0])
        for offset, line in enumerate(row):
            if offset:
                output.append("  ")
                length += 2
            value = line["text"]
            output.append(value)
            spans.append([length, line["glyphs"]])
            length += len(value)
        output.append("\n")
        length += 1
    return "".join(output).rstrip("\n"), spans


def extract_page(page, settings, model):
    warnings = []
    page_dimensions(page, 72)
    logs = page.get_bboxlog()
    hidden = any(item[0] == "ignore-text" for item in logs) or any(
        item.get("type") == 3 or item.get("opacity", 1) <= 0.01 for item in page.get_texttrace()
    )
    uses_images = any(item[0] == "fill-image" for item in logs)
    forms_or_annotations = page.first_widget is not None or page.first_annot is not None
    if forms_or_annotations:
        warnings.append("This page uses fields or annotations. Review its rendered appearance for visible values.")
    if hidden:
        warnings.append("Invisible text found. Text was read from rendered pixels to avoid including the hidden layer.")
    try:
        native = [] if hidden or settings.ocr == "always" else direct_lines(page)
    except DocumentError:
        native = []
        warnings.append("The native text layer exceeded the extraction limit; OCR was attempted.")
    native_value = "".join(line["text"] for line in native)
    unreliable = bool(native_value) and native_value.count("\ufffd") > max(1, len(native_value) * .015)
    if unreliable:
        native = []
        warnings.append("The PDF text encoding appears unreliable. OCR was attempted.")
    ocr = not native or uses_images or forms_or_annotations or settings.ocr == "always"
    recognized, codes = [], []
    vision_failed = False
    if ocr or VISION.is_file():
        try:
            recognized, codes = local_vision(page, ocr)
        except (DocumentError, subprocess.SubprocessError, OSError, ValueError):
            vision_failed = True
            warnings.append("Local visual detection failed. Review the image and any missing text.")
    if not VISION.is_file():
        warnings.append("Automatic barcode scanning is unavailable. Inspect the page for codes.")
    if ocr and not recognized:
        warnings.append("OCR returned no usable text. Confirm that the page is blank or review the missing text.")
    if uses_images:
        warnings.append("Image content may contain signatures or identifiers. Inspect it manually.")
    if any(line["score"] < 0.78 for line in recognized):
        warnings.append("OCR confidence was low. Compare the text with the page image.")
    if any(re.search(r"\b(?:signature|signed by)\b", line["text"], re.I) for line in native + recognized):
        warnings.append("A signature field may contain handwritten information. Inspect it manually.")
    if not model:
        warnings.append("Privacy Filter was unavailable for this page. Only local rules were used.")

    native_count = len(native)
    native.extend(line for line in recognized if not any(
        contains(original["box"], line["box"], .6) for original in native[:native_count]
    ))
    if page.rotation and native_count:
        native[:native_count] = sorted(native[:native_count], key=lambda line: (
            (fitz.Rect(line["box"][0] * page.rect.width, line["box"][1] * page.rect.height,
                       line["box"][2] * page.rect.width, line["box"][3] * page.rect.height)
             * page.derotation_matrix).y0,
            (fitz.Point(line["box"][0] * page.rect.width, line["box"][1] * page.rect.height)
             * page.derotation_matrix).x,
        ))
    text, spans = layout(native, page, bool(page.rotation and native_count))
    if len(text) > MAX_PAGE_CHARS:
        raise DocumentError("The page contains too much text to review within the safety limit.")
    if not text:
        warnings.append("No text was extracted. This page will be identified explicitly in the text export.")
    hits, rule_warnings = detect(text, settings, model)
    warnings.extend(rule_warnings)
    findings = []
    for hit in hits:
        boxes = []
        for start, glyphs in spans:
            left, right = max(0, hit.start - start), min(len(glyphs), hit.end - start)
            if left < right:
                visible = [box for box in glyphs[left:right] if box and area(box) > 0]
                if visible:
                    boxes.append(clipped_box(union(visible), 1.7 / page.rect.width, 1.7 / page.rect.height))
        if not boxes:
            warnings.append("A text finding has no visual coordinates. Draw a region if it appears on the page.")
        findings.append({**asdict(hit), "boxes": boxes, "value": text[hit.start:hit.end]})
    for code in codes:
        if code["text"] in settings.enabled:
            box = clipped_box(code["box"], 4 / page.rect.width, 4 / page.rect.height)
            findings.append({"start": None, "end": None, "category": code["text"],
                             "source": "Apple Vision", "alias": "", "boxes": [box], "value": ""})
    method = "Mixed text and OCR" if native_count and len(native) > native_count else (
        "Local OCR" if recognized and not native_count else "PDF text" if native_count else "No text"
    )
    return {"text": text, "spans": spans, "findings": findings, "warnings": list(dict.fromkeys(warnings)),
            "size": [page.rect.width, page.rect.height], "method": method,
            "ocr_incomplete": bool(ocr and (not recognized or vision_failed)),
            "type": document_type(text)}


def approved_boxes(page):
    return [box for finding in page["findings"] if finding["decision"] == "approved" for box in finding["boxes"]]


def placeholder(finding, generated):
    category = finding["category"]
    if finding.get("alias"):
        return f'[{finding["alias"].upper()}]'
    if category == "person":
        key = norm(finding["value"])
        return generated.setdefault(key, f"[PERSON {len(generated) + 1:02}]")
    return f'[REDACTED {PLACEHOLDERS.get(category, category.upper())}]'


def sanitized_page(page, generated):
    text = page["text"]
    edits = []
    visual = 0
    for mark in page["findings"]:
        if mark["decision"] != "approved":
            continue
        if mark["start"] is not None:
            edits.append((mark["start"], mark["end"], placeholder(mark, generated), 0))
            continue
        before = len(edits)
        for start, glyphs in page["spans"]:
            matched = [i for i, box in enumerate(glyphs, start) if box and any(
                intersection(region, box) > 0 for region in mark["boxes"]
            )]
            for index in matched:
                edits.append((index, index + 1, placeholder(mark, generated), 1))
        if len(edits) == before:
            visual += 1
    # If a visual region intersects even part of a word, suppress the whole
    # token in text. Include direct, manual and image-based marks in one pass.
    words = list(re.finditer(r"\S+", text))
    visual_ranges = sorted((a, b) for a, b, _, priority in edits if priority)
    expanded = []
    cursor = 0
    for word in words:
        while cursor < len(visual_ranges) and visual_ranges[cursor][1] <= word.start():
            cursor += 1
        if cursor < len(visual_ranges) and visual_ranges[cursor][0] < word.end():
            expanded.append((word.start(), word.end(), "[REDACTED REGION]", 1))
    resolved = []
    for a, b, value, priority in sorted([entry for entry in edits if not entry[3]] + expanded):
        if resolved and a < resolved[-1][1]:
            left, right, old, current_priority = resolved.pop()
            resolved.append((left, max(b, right), value if priority < current_priority else old,
                             min(priority, current_priority)))
        else:
            resolved.append((a, b, value, priority))
    output = []
    cursor = 0
    for a, b, value, _ in resolved:
        output.extend([text[cursor:a], value])
        cursor = b
    output.append(text[cursor:])
    if not text:
        output.append("[NO TEXT EXTRACTED — REVIEW ORIGINAL PAGE]")
    if page.get("ocr_incomplete") and text:
        output.append("\n[OCR INCOMPLETE — REVIEW ORIGINAL PAGE]")
    for _ in range(visual):
        output.append("\n[VISUAL REDACTION — NO CORRESPONDING TEXT]")
    return "".join(output)


def masked_image(page, boxes, dpi):
    pixmap = page_pixels(page, dpi)
    image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
    draw = ImageDraw.Draw(image)
    rectangles = []
    for x0, y0, x1, y1 in boxes:
        # Outward rounding and a one-pixel fence cover subpixel boundaries.
        left = max(0, math.floor(x0 * image.width) - 1)
        top = max(0, math.floor(y0 * image.height) - 1)
        right = min(image.width, math.ceil(x1 * image.width) + 1)
        bottom = min(image.height, math.ceil(y1 * image.height) + 1)
        draw.rectangle((left, top, right - 1, bottom - 1), fill=(0, 0, 0))
        rectangles.append((left, top, right, bottom))
    return image, rectangles


def render_preview(path, password, index, boxes):
    with open_pdf(path, password) as doc:
        page = doc[index]
        # Keep review previews bounded even for very large sheets.
        dpi = max(10, min(132, int(72 * 1600 / max(page.rect.width, page.rect.height))))
        image, _ = masked_image(page, boxes, dpi)
        with BytesIO() as output:
            image.save(output, "PNG", optimize=False)
            return output.getvalue()


def verify_export(path, expected):
    with fitz.open(path) as pdf:
        if (pdf.page_count != len(expected) or pdf.embfile_count() or pdf.get_xml_metadata()
                or pdf.is_form_pdf or pdf.is_encrypted or pdf.version_count != 1):
            raise DocumentError("PDF verification failed: unexpected document properties.")
        if any(value for key, value in pdf.metadata.items() if key not in {"format", "encryption"}):
            raise DocumentError("PDF verification failed: unexpected metadata.")
        catalog = pdf.pdf_catalog()
        catalog_keys = set(pdf.xref_get_keys(catalog))
        if catalog_keys - {"Type", "Pages", "Info"} or pdf.xref_get_key(catalog, "Info")[0] != "null":
            raise DocumentError("PDF verification failed: unexpected catalog objects.")
        for page, (checksum, shape, regions) in zip(pdf, expected, strict=True):
            images = page.get_images(full=True)
            if (len(images) != 1 or images[0][1] or page.get_text().strip() or page.first_annot
                    or page.first_widget or page.get_links() or page.get_fonts() or page.get_drawings()
                    or page.get_xobjects()):
                raise DocumentError("PDF verification failed: unexpected page objects.")
            if set(pdf.xref_get_keys(page.xref)) - {"Type", "MediaBox", "Rotate", "Resources", "Parent", "Contents"}:
                raise DocumentError("PDF verification failed: unexpected page properties.")
            xref = images[0][0]
            if set(pdf.xref_get_keys(xref)) - {"DecodeParms", "Type", "Subtype", "Width", "Height",
                                              "BitsPerComponent", "ColorSpace", "Length", "Filter",
                                              "Interpolate", "Intent"}:
                raise DocumentError("PDF verification failed: unexpected image properties.")
            pixels = fitz.Pixmap(pdf, xref)
            if ((pixels.width, pixels.height) != shape or pixels.alpha or pixels.n != 3
                    or sha256(pixels.samples_mv).hexdigest() != checksum):
                raise DocumentError("PDF verification failed: raster differs from the sanitized image.")
            extracted = Image.frombytes("RGB", shape, pixels.samples)
            if any(extracted.crop(box).getbbox() for box in regions):
                raise DocumentError("PDF verification failed: a masked region contains non-black pixels.")
            rendered = page.get_pixmap(matrix=fitz.Matrix(shape[0] / page.rect.width, shape[1] / page.rect.height),
                                       colorspace=fitz.csRGB, alpha=False)
            appearance = Image.frombytes("RGB", (rendered.width, rendered.height), rendered.samples)
            for x0, y0, x1, y1 in regions:
                if x1 - x0 > 4 and y1 - y0 > 4 and appearance.crop((x0 + 2, y0 + 2, x1 - 2, y1 - 2)).getbbox():
                    raise DocumentError("PDF verification failed: rendered mask was not opaque.")
            placements = page.get_image_rects(xref)
            if len(placements) != 1 or any(abs(a - b) > .05 for a, b in zip(placements[0], page.rect)):
                raise DocumentError("PDF verification failed: raster placement differs from the page.")
    return {"pages": len(expected), "regions": sum(len(row[2]) for row in expected), "bytes": path.stat().st_size}


def export_pdf(path, password, target, pages, dpi):
    expected, encoded_bytes = [], 0
    started = time.monotonic()
    with open_pdf(path, password) as source, fitz.open() as dest:
        if len(pages) != source.page_count:
            raise DocumentError("PDF export received an incomplete page review.")
        for page, boxes in zip(source, pages, strict=True):
            if time.monotonic() - started > 240:
                raise DocumentError("PDF rasterization exceeded the document time limit.")
            image, regions = masked_image(page, boxes, dpi)
            expected.append((sha256(image.tobytes()).hexdigest(), image.size, regions))
            with BytesIO() as buffer:
                image.save(buffer, "PNG", compress_level=3)
                data = buffer.getvalue()
            encoded_bytes += len(data)
            if encoded_bytes > MAX_PDF_BYTES:
                raise DocumentError("Rasterized PDF is too large. Try a lower resolution.")
            output = dest.new_page(width=page.rect.width, height=page.rect.height)
            output.insert_image(output.rect, stream=data, keep_proportion=False)
        dest.set_metadata({})
        dest.xref_set_key(dest.pdf_catalog(), "Info", "null")
        dest.save(target, garbage=4, deflate=True, no_new_id=True)
    return verify_export(Path(target), expected)
