"""Read structured documents without consulting filenames for values."""

import csv, io, re, hashlib
from functools import lru_cache
from importlib.util import find_spec
from threading import Lock
from PIL import Image
from pypdf import PdfReader
from .domain import FIELDS, normalize, unique

OCR = bool(find_spec("rapidocr_onnxruntime") and find_spec("pypdfium2"))
lock = Lock()


@lru_cache
def recognizer():
    from rapidocr_onnxruntime import RapidOCR

    return RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1)


def scan(img):
    if img.width * img.height > 12_000_000:
        raise ValueError("Image exceeds 12 megapixels")
    img.load()
    if not OCR:
        return ""
    with lock:
        lines, _ = recognizer()(img.convert("RGB"))
    return "\n".join(x[1] for x in lines or [])


def parse(name, data):
    if not 0 < len(data) <= 4_000_000:
        raise ValueError("Provide a nonempty file up to 4 MB")
    name = re.sub(r"[^A-Za-z0-9._-]", "_", name.replace("\\", "/").split("/")[-1])[-90:]
    ext = name.rsplit(".", 1)[-1].lower()
    stream = io.BytesIO(data)
    rows = []
    method = "CSV"
    if ext == "csv":
        text = data.decode("utf-8-sig")
        if "\0" in text:
            raise ValueError("Invalid CSV")
        reader = csv.DictReader(io.StringIO(text), strict=True)
        cols = reader.fieldnames or []
        keys = {"kind"} | set(" ".join(FIELDS.values()).split())
        if "kind" not in cols or len(cols) != len(set(cols)) or set(cols) - keys:
            raise ValueError("Use the CSV template headers including kind")
        for d in reader:
            if None in d or None in d.values():
                raise ValueError("CSV column count mismatch")
            if len(rows) >= 80:
                raise ValueError("Maximum 80 records per document")
            rows.append(
                dict(
                    raw=d,
                    where=f"Row {reader.line_num}",
                    quote=" · ".join(f"{k}={v}" for k, v in d.items() if v),
                )
            )
    else:
        pages = []
        if ext == "pdf" and data.startswith(b"%PDF-"):
            pdf = PdfReader(stream)
            if pdf.is_encrypted or not 1 <= len(pdf.pages) <= 6:
                raise ValueError("Use an unencrypted PDF of 1–6 pages")
            for n, page in enumerate(pdf.pages):
                body = page.extract_text().strip()
                method1 = "PDF text"
                if not body:
                    method1 = "OCR" if OCR else "Manual"
                    if OCR:
                        import pypdfium2 as pdfium

                        with lock:
                            doc = pdfium.PdfDocument(data)
                            pg = doc[n]
                            if pg.get_width() * pg.get_height() * 4 > 12000000:
                                raise ValueError("Page too large")
                            img = pg.render(scale=2).to_pil().copy()
                            doc.close()
                        body = scan(img)
                pages.append((body, method1))
        elif ext in ("png", "jpg", "jpeg"):
            img = Image.open(stream, formats=["PNG", "JPEG"])
            pages = [(scan(img), "OCR" if OCR else "Manual")]
        else:
            raise ValueError("File content must match CSV, PDF, PNG or JPEG")
        method = " / ".join(sorted(set(m for _, m in pages)))
        for n, (body, m) in enumerate(pages, 1):
            if len(body) > 12000:
                raise ValueError("Too much text on page")
            fields = {}
            for line in body.splitlines():
                match = re.match(r"^\s*([A-Za-z_ ]+?)\s*[:：]\s*(.+)$", line)
                if not match:
                    continue
                key = match[1].lower().replace(" ", "_")
                if m == "OCR" and key == "ld":
                    key = "id"
                key = {
                    "invoice_id": "id",
                    "receipt_id": "receipt",
                    "evidence_id": "id",
                    "issue_date": "date",
                    "net_amount": "amount",
                    "gross_amount": "amount",
                    "references": "refs",
                    "shipping_bills": "bills",
                }.get(key, key)
                if key in fields:
                    raise ValueError("Repeated field on page · use one record per page")
                if key in {"kind"} | set(" ".join(FIELDS.values()).split()):
                    fields[key] = match[2].strip()
            if (
                fields.get("kind", "").lower() == "receipt"
                and "receipt" in fields
                and "id" not in fields
            ):
                fields["id"] = fields.pop("receipt")
            if not fields and m == "PDF text":
                raise ValueError("No supported fields found in PDF")
            rows.append(dict(raw=fields, where=f"Page {n} · {m}", quote=body))
    if not rows:
        raise ValueError("No records found")
    return dict(
        name=name, digest=hashlib.sha256(data).hexdigest(), method=method, rows=rows
    )


def entries(docs):
    return unique(
        normalize(row.get("edited", row["raw"]))
        for doc in docs
        for row in doc["rows"]
        if not row.get("excluded")
    )
