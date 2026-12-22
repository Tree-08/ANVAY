"""Read structured documents without consulting filenames for values."""

import csv, io, re, hashlib
from dataclasses import replace
from functools import lru_cache
from importlib.util import find_spec
from threading import Lock
from time import monotonic
from PIL import Image
from pypdf import PdfReader
from .domain import AMOUNT, CURRENCIES, FIELDS, cents, normalize

OCR = bool(find_spec("rapidocr_onnxruntime") and find_spec("pypdfium2"))
lock = Lock()
PAGE_BYTES = 1_000_000  # decompressed drawing instructions per page
PAGE_SECONDS = 5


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


def drawing_bytes(page):
    """Decompressed instruction size, including nested forms, before parsing any."""
    contents = page.get("/Contents")
    contents = contents.get_object() if contents is not None else None
    parts = contents if isinstance(contents, list) else [contents]
    total = sum(len(p.get_object().get_data()) for p in parts if p is not None)
    todo, seen = [page.get("/Resources")], set()
    while todo and total <= PAGE_BYTES:
        resources = todo.pop()
        resources = resources.get_object() if resources is not None else {}
        forms = resources.get("/XObject")
        for ref in (forms.get_object() if forms is not None else {}).values():
            form = ref.get_object()
            if id(form) in seen or form.get("/Subtype") != "/Form":
                continue
            seen.add(id(form))
            total += len(form.get_data())
            todo.append(form.get("/Resources"))
    return total


def page_text(page):
    """Extract text within a size and time budget, a small file can expand hugely."""
    if drawing_bytes(page) > PAGE_BYTES:
        raise ValueError("PDF page is too complex to read safely")
    deadline = monotonic() + PAGE_SECONDS

    def watch(*_):
        if monotonic() > deadline:
            raise ValueError("PDF page took too long to read")

    return page.extract_text(visitor_operand_before=watch).strip()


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
            quote, spans = "", {}
            for k, v in d.items():
                if v:
                    quote += (" · " if quote else "") + k + "="
                    spans[k] = [len(quote), len(quote) + len(v)]
                    quote += v
            rows.append(
                dict(raw=d, where=f"Row {reader.line_num}", quote=quote, spans=spans)
            )
    else:
        pages = []
        if ext == "pdf" and data.startswith(b"%PDF-"):
            pdf = PdfReader(stream)
            if pdf.is_encrypted or not 1 <= len(pdf.pages) <= 6:
                raise ValueError("Use an unencrypted PDF of 1–6 pages")
            for n, page in enumerate(pdf.pages):
                body = page_text(page)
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
            fields, spans = {}, {}
            position = 0
            for full in body.splitlines(keepends=True):
                line, start = full.rstrip("\r\n"), position
                position += len(full)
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
                    begin = start + match.start(2)
                    spans[key] = [begin, begin + len(fields[key])]
            if (
                fields.get("kind", "").lower() == "receipt"
                and "receipt" in fields
                and "id" not in fields
            ):
                fields["id"] = fields.pop("receipt")
                spans["id"] = spans.pop("receipt")
            if not fields and m == "PDF text":
                raise ValueError("No supported fields found in PDF")
            rows.append(
                dict(raw=fields, where=f"Page {n} · {m}", quote=body, spans=spans)
            )
    if not rows:
        raise ValueError("No records found")
    return dict(
        name=name, digest=hashlib.sha256(data).hexdigest(), method=method, rows=rows
    )


# Digits inside an ID, a date or a longer number are not an amount.
STATED = re.compile(
    r"(?:(?<![\w.,/-])|(?<=" + r")|(?<=".join(sorted(CURRENCIES)) + r"))"
    rf"{AMOUNT}(?![\w]|[.,/-][0-9])"
)


def locate(key, value, quote):
    """Find where the document itself states a typed value. None if it does not."""
    if key == "amount":
        for m in STATED.finditer(quote):
            try:
                if cents(m[0]) == cents(value):
                    return [[m.start(), m.end()]]
            except ValueError:
                continue
        return None
    parts = re.split(r"[,|;=]", value) if key in ("refs", "bills", "allocations") else [value]
    spans = []
    for part in parts:
        if key == "allocations" and re.fullmatch(AMOUNT, part.strip()):
            found = locate("amount", part.strip(), quote)
            if not found:
                return None
            spans += found
            continue
        words = r"\s+".join(re.escape(w) for w in part.split())
        m = words and re.search(rf"(?<![\w-]){words}(?![\w-])", quote, re.IGNORECASE)
        if not m:
            return None
        spans.append([m.start(), m.end()])
    return spans


def same(key, a, b):
    if " ".join(a.split()).casefold() == " ".join(b.split()).casefold():
        return True
    try:
        return key == "amount" and cents(a.strip()) == cents(b.strip())
    except ValueError:
        return False


def inspect(row):
    """Compare the values in use with the document. Record origin and position.

    source   read from a labelled field
    found    typed by the analyst, and the document states the same value
    changed  the document states something else
    missing  the document does not state it
    chosen   a classification picked by the analyst, not a fact in the document
    """
    raw, used = row["raw"], row.get("edited", row["raw"])
    origin, marks = {}, {}
    for k, v in used.items():
        if not v.strip():
            continue
        stated = raw.get(k, "").strip()
        if stated and same(k, stated, v):
            origin[k] = "source"
            if k in row.get("spans", {}):
                marks[k] = [row["spans"][k]]
        elif stated:
            origin[k] = "changed"
        else:
            marks[k] = locate(k, v, row["quote"])
            origin[k] = "found" if marks[k] else "missing"
            if not marks[k] and k in ("kind", "type"):
                origin[k] = "chosen"
            if not marks[k]:
                del marks[k]
    for k, v in raw.items():
        if v.strip() and k not in origin and used.get("kind", "").lower() == raw.get(
            "kind", ""
        ).lower():
            origin[k] = "changed"
    row["origin"], row["marks"] = origin, marks
    return tuple(sorted(k for k, o in origin.items() if o in ("changed", "missing")))


def entries(docs):
    out = []
    for doc in docs:
        for row in doc["rows"]:
            entered = inspect(row)
            if not row.get("excluded"):
                e = normalize(row.get("edited", row["raw"]))
                out.append(
                    replace(e, entered=entered, vouched=bool(row.get("vouched")))
                )
    return out
