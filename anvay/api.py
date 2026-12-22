import json, os, sqlite3, uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from fastapi import FastAPI, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ConfigDict
from .domain import FIELDS
from .files import parse, entries, OCR
from .engine import reconcile
from .fixtures import CASES, ROOT, SAMPLES
from .reports import report

app = FastAPI(title="Anvay · local reconciliation")
DB = Path(os.environ.get("ANVAY_DB", ROOT / "local" / "book.sqlite"))


def token():
    return uuid.uuid4().hex


@app.exception_handler(ValueError)
async def invalid(_, exc):
    return JSONResponse({"detail": str(exc)}, 422)


@app.exception_handler(RequestValidationError)
async def malformed(_, exc):
    return JSONResponse({"detail": "Check the request fields and revision"}, 422)


@app.middleware("http")
async def sizes(request: Request, call_next):
    if request.method == "POST":
        length = request.headers.get("content-length", "")
        if not length.isdigit() or int(length) > 4200000:
            return JSONResponse(
                {"detail": "Request exceeds 4 MB or has no length"}, 413
            )
        if request.headers.get("sec-fetch-site") == "cross-site":
            return JSONResponse({"detail": "Use the local workspace"}, 403)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "no-store"
    return response


def fresh(key, demo):
    return dict(id=key, demo=demo, docs=[], events=[], decision="", request="")


def update(c):
    records = entries(c["docs"])
    if len(records) > 200:
        raise ValueError("Maximum 200 records per case")
    c["records"] = [e.dump() for e in records]
    c["result"] = reconcile(records)
    c["title"] = next((e.exporter for e in records if e.exporter), "Imported evidence")
    c["buyer"] = next(
        (e.buyer for e in records if e.buyer),
        next((e.payer for e in records if e.payer), "Unknown buyer"),
    )


def event(c, text, role="Analyst"):
    c["version"] = token()
    c["events"].append(
        dict(
            at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            role=role,
            text=text,
            version=c["version"],
        )
    )


def save(db, c):
    db.execute("INSERT OR REPLACE INTO cases VALUES(?,?)", (c["id"], json.dumps(c)))


def attach(db, c, name, data):
    doc = parse(name, data)
    db.execute("INSERT OR IGNORE INTO blobs VALUES(?,?)", (doc["digest"], data))
    c["docs"].append(doc)


def sample(db, c, name):
    attach(db, c, name, (SAMPLES / name).read_bytes())


def seed(db):
    for k in CASES:
        c = fresh(k, True)
        sample(db, c, f"case-{k}.csv")
        if k == "901":
            sample(db, c, "advice-901.pdf")
        update(c)
        event(c, "Loaded synthetic records", "System")
        save(db, c)
    db.execute(
        "DELETE FROM blobs WHERE digest NOT IN (SELECT json_extract(j.value,'$.digest') FROM cases, json_each(body,'$.docs') j)"
    )


@contextmanager
def transaction():
    DB.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB, timeout=10)
    try:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS cases(id TEXT PRIMARY KEY,body TEXT)")
        db.execute(
            "CREATE TABLE IF NOT EXISTS blobs(digest TEXT PRIMARY KEY,data BLOB)"
        )
        db.execute(
            "CREATE TABLE IF NOT EXISTS staged(token TEXT PRIMARY KEY,doc TEXT,data BLOB,created INTEGER)"
        )
        db.execute("DELETE FROM staged WHERE created < unixepoch()-1800")
        if not db.execute("SELECT 1 FROM cases LIMIT 1").fetchone():
            seed(db)
        yield db
        db.commit()
    finally:
        db.close()


def read(db, key, version=None):
    row = db.execute("SELECT body FROM cases WHERE id=?", (key,)).fetchone()
    if not row:
        raise HTTPException(404, "Case not found")
    c = json.loads(row[0])
    if version is not None and version != c["version"]:
        raise HTTPException(409, "Revision changed. Reload before reviewing.")
    return c


def protect(db, c):
    ids = {(e["kind"], e["id"]) for e in c["records"]}
    for (body,) in db.execute("SELECT body FROM cases WHERE id!=?", (c["id"],)):
        other = json.loads(body)
        if other["demo"] == c["demo"] and ids.intersection(
            (e["kind"], e["id"]) for e in other["records"]
        ):
            raise HTTPException(
                409,
                "Record already belongs to case "
                + other["id"]
                + ". Add evidence there.",
            )


@app.get("/api/cases")
def cases():
    with transaction() as db:
        return dict(
            cases=[
                json.loads(row[0])
                for row in db.execute("SELECT body FROM cases ORDER BY id")
            ],
            ocr=OCR,
            fields=FIELDS,
        )


@app.get("/api/cases/{key}")
def detail(key: str):
    with transaction() as db:
        return read(db, key)


@app.post("/api/demo/reset")
def reset():
    """Replace synthetic cases only. Local imports stay intact."""
    with transaction() as db:
        seed(db)
    return {"ok": True}


@app.post("/api/imports")
def stage(file: UploadFile):
    """Parse a local file for field review. Nothing is posted to the ledger."""
    data = file.file.read(4000001)
    try:
        doc = parse(file.filename or "", data)
    except Exception as exc:
        raise HTTPException(
            422,
            str(exc)
            if type(exc) == ValueError
            else "Unable to parse document. Check format and contents.",
        ) from None
    nonce = token()
    with transaction() as db:
        db.execute(
            "INSERT INTO staged VALUES(?,?,?,unixepoch())",
            (nonce, json.dumps(doc), data),
        )
    return dict(token=nonce, doc=doc)


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: str
    action: Literal[
        "import",
        "correct",
        "exclude",
        "restore",
        "request",
        "simulate",
        "confirm",
        "reject",
        "reopen",
        "reconcile",
    ]
    token: str = ""
    digest: str = ""
    index: int = Field(default=0, ge=0, lt=80)
    rows: list[dict[str, str]] = Field(default_factory=list, max_length=80)
    note: str = Field(default="", max_length=250)


@app.post("/api/cases/{key}")
def change(key: str, body: Change):
    """Use key 'new' for a local case. Every change to an existing case requires the current version."""
    act = body.action
    with transaction() as db:
        c = (
            fresh("L-" + token()[:8], False)
            if key == "new" and act == "import"
            else read(db, key, body.version)
        )
        old = c.get("result", {})
        if c["decision"] and act != "reopen":
            raise HTTPException(409, "Reopen the decision first")
        role = "Analyst"
        if act == "reopen":
            if not c["decision"]:
                raise HTTPException(409, "No decision to reopen")
            text = "Reopened " + c["decision"].lower() + " decision"
            c["decision"] = ""
            update(c)
        elif act in ("confirm", "reject"):
            if act == "confirm" and old["status"] != "Ready for review":
                raise HTTPException(409, "Resolve exceptions before confirming")
            c["decision"] = "Confirmed" if act == "confirm" else "Rejected"
            old["status"] = c["decision"]
            old["action"] = "View local decision"
            text = (
                c["decision"]
                + " locally · "
                + ", ".join(
                    o["receipt"] + " to " + " + ".join(o["refs"]) for o in old["links"]
                )
            )
            c["request"] = ""
        elif act == "request":
            c["request"] = body.note or old["action"]
            text = "Evidence requested locally · " + c["request"]
        else:
            text = "Recomputed reconciliation"
            if act == "simulate":
                if not c["request"] or key not in ("901", "902"):
                    raise HTTPException(409, "Request evidence in a demo case first")
                name = "charge-150.pdf" if key == "901" else "advice-902.pdf"
                if any(d["name"] == name for d in c["docs"]):
                    raise HTTPException(
                        409, "Document already supplied. Check the evidence rows."
                    )
                sample(db, c, name)
                role = ("Bank" if key == "901" else "Buyer") + " (simulation)"
                text = "Provided " + name
            if act in ("exclude", "restore"):
                doc = next((d for d in c["docs"] if d["digest"] == body.digest), None)
                if not doc or body.index >= len(doc["rows"]):
                    raise HTTPException(404, "Source row missing")
                row = doc["rows"][body.index]
                row["excluded"] = act == "exclude"
                text = (
                    ("Excluded " if row["excluded"] else "Restored ")
                    + doc["name"]
                    + " · "
                    + row["where"]
                )
            if act in ("import", "correct"):
                if act == "import":
                    row = db.execute(
                        "SELECT doc,data FROM staged WHERE token=?", (body.token,)
                    ).fetchone()
                    if not row:
                        raise HTTPException(
                            409, "Upload expired. Select the file again."
                        )
                    doc = json.loads(row[0])
                    db.execute("DELETE FROM staged WHERE token=?", (body.token,))
                    if any(d["digest"] == doc["digest"] for d in c["docs"]):
                        return c
                    db.execute(
                        "INSERT OR IGNORE INTO blobs VALUES(?,?)",
                        (doc["digest"], row[1]),
                    )
                    c["docs"].append(doc)
                else:
                    doc = next(
                        (d for d in c["docs"] if d["digest"] == body.digest), None
                    )
                    if not doc:
                        raise HTTPException(404, "Source missing")
                if len(body.rows) != len(doc["rows"]):
                    raise ValueError("Review all rows")
                text = ("Reviewed " if act == "import" else "Corrected ") + doc["name"]
                for r, edits in zip(doc["rows"], body.rows):
                    prev = r.get("edited", r["raw"])
                    for k in sorted(set(prev) | set(edits)):
                        if prev.get(k, "") != edits.get(k, ""):
                            text += f" · {r['where']} {k} {prev.get(k, '')} → {edits.get(k, '')}"
                    r["edited"] = edits
            if len(c["docs"]) > 40:
                raise ValueError("Limit of 40 documents per case")
            update(c)
            protect(db, c)
            r = c["result"]
            if old and (old["gap"], old["status"]) != (r["gap"], r["status"]):
                from .domain import money

                text += f" · {old['status']} → {r['status']} · gap {money(old['gap'])} → {money(r['gap'])}"
            if act == "simulate" or r["status"] == "Ready for review":
                c["request"] = ""
        if body.note and act != "request":
            text += " · " + body.note
        event(c, text, role)
        if act in ("confirm", "reject"):
            c["events"][-1]["snapshot"] = dict(result=c["result"], records=c["records"])
        save(db, c)
        return c


@app.get("/api/cases/{key}/evidence/{digest}")
def evidence(key: str, digest: str):
    with transaction() as db:
        doc = next((d for d in read(db, key)["docs"] if d["digest"] == digest), None)
        if not doc:
            raise HTTPException(404, "No such evidence")
        data = db.execute(
            "SELECT data FROM blobs WHERE digest=?", (digest,)
        ).fetchone()[0]
        return Response(
            data,
            media_type="application/octet-stream",
            headers={
                "Content-Disposition": 'attachment; filename="' + doc["name"] + '"'
            },
        )


@app.get("/api/cases/{key}/report/{fmt}")
def export(key: str, fmt: Literal["pdf", "csv"]):
    with transaction() as db:
        c = read(db, key)
    return Response(
        report(c, fmt),
        media_type="application/pdf" if fmt == "pdf" else "text/csv",
        headers={"Content-Disposition": f"attachment; filename=anvay-{key}.{fmt}"},
    )


@app.get("/api/benchmark")
def benchmark():
    path = ROOT / "results" / "benchmark.json"
    return json.loads(path.read_text(encoding="utf8")) if path.exists() else None


app.mount("/samples", StaticFiles(directory=SAMPLES))
if (ROOT / "dist").exists():
    app.mount("/", StaticFiles(directory=ROOT / "dist", html=True))
