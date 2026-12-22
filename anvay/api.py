import json, logging, os, sqlite3, uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from fastapi import FastAPI, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel, Field, ConfigDict
from .domain import FIELDS, money, unique
from .files import parse, entries, inspect, OCR
from .engine import reconcile
from .fixtures import CASES, ROOT, SAMPLES
from .reports import report

app = FastAPI(title="Anvay · local reconciliation")
DB = Path(os.environ.get("ANVAY_DB", ROOT / "local" / "book.sqlite"))
SCHEMA = 2  # raise when stored results need recomputing
STAGED = 40  # uploads waiting for review
HOSTS = os.environ.get("ANVAY_HOSTS", "127.0.0.1,localhost,testserver").split(",")
# A page on another site cannot reach the local ledger by renaming itself.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=HOSTS)


def token():
    return uuid.uuid4().hex


@app.exception_handler(ValueError)
async def invalid(_, exc):
    return JSONResponse({"detail": str(exc)}, 422)


@app.exception_handler(RequestValidationError)
async def malformed(_, exc):
    return JSONResponse({"detail": "Check the request fields and revision"}, 422)


@app.exception_handler(Exception)
async def unexpected(_, exc):
    logging.getLogger("anvay").error("Unhandled %s", type(exc).__name__)
    return JSONResponse({"detail": "Unexpected error. Nothing was saved."}, 500)


@app.middleware("http")
async def sizes(request: Request, call_next):
    if request.method == "POST":
        length = request.headers.get("content-length", "")
        if not length.isdigit() or int(length) > 4200000:
            return JSONResponse(
                {"detail": "Request exceeds 4 MB or has no length"}, 413
            )
        if request.headers.get("sec-fetch-site") in ("cross-site", "same-site"):
            return JSONResponse({"detail": "Use the local workspace"}, 403)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "no-store"
    return response


def fresh(key, demo):
    return dict(id=key, demo=demo, docs=[], events=[], decision="", request="")


def update(c):
    stated = entries(c["docs"])
    records, _ = unique(stated)
    if len(records) > 200:
        raise ValueError("Maximum 200 records per case")
    c["records"] = [e.dump() for e in records]
    c["result"] = reconcile(stated)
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


def upgrade(db):
    """Bring cases stored by an earlier version up to the current result shape."""
    for (body,) in db.execute("SELECT body FROM cases").fetchall():
        c = json.loads(body)
        stored = c["result"]
        try:
            update(c)
        except ValueError:
            # A record the current rules refuse. Show it as stored.
            c["result"] = reconcile([])
            c["decision"] = c["decision"] or "Rejected"
        if c["decision"]:
            # Keep the decided amounts. Only fill in fields that did not exist.
            c["result"] = {**c["result"], "confirm": "", **stored}
            for o in c["result"]["links"]:
                for k, v in dict(open=0, fee_vouched=0, interchangeable=False).items():
                    o.setdefault(k, v)
        save(db, c)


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


def prepared():
    if not DB.exists():
        return False
    db = sqlite3.connect(DB, timeout=10)
    try:
        return db.execute("PRAGMA user_version").fetchone()[0] == SCHEMA
    finally:
        db.close()


@contextmanager
def reading():
    """Read without the write lock. The first call creates or upgrades the ledger."""
    if not prepared():
        with transaction():
            pass
    db = sqlite3.connect(DB, timeout=10)
    try:
        yield db
    finally:
        db.close()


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
        elif db.execute("PRAGMA user_version").fetchone()[0] < SCHEMA:
            upgrade(db)
        db.execute(f"PRAGMA user_version={SCHEMA}")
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
    # A relation describes two companies and may support many cases.
    ids = {(e["kind"], e["id"]) for e in c["records"] if e["kind"] != "relation"}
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
    with reading() as db:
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
    with reading() as db:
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
    for row in doc["rows"]:
        inspect(row)
    with transaction() as db:
        db.execute(
            "INSERT INTO staged VALUES(?,?,?,unixepoch())",
            (nonce, json.dumps(doc), data),
        )
        db.execute(
            "DELETE FROM staged WHERE rowid NOT IN (SELECT rowid FROM staged ORDER BY rowid DESC LIMIT ?)",
            (STAGED,),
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
        "vouch",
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
    accept_open: bool = False


@app.post("/api/cases/{key}")
def change(key: str, body: Change):
    """Use key 'new' for a local case. Every change to an existing case requires the current version."""
    act = body.action
    body.note = body.note.strip()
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
            if act == "reject" and not old["links"]:
                raise HTTPException(409, "There is no proposal to reject")
            left = " and ".join(
                f"{old['currency']} {money(old[k])} {word}"
                for k, word in (("gap", "unexplained"), ("unapplied", "unapplied"))
                if old[k]
            )
            if act == "confirm":
                if not old["confirm"]:
                    raise HTTPException(409, "Resolve exceptions before confirming")
                if old["confirm"] == "partial" and not (body.accept_open and body.note):
                    raise HTTPException(
                        409, f"Confirming leaves {left}. Accept this and give a reason."
                    )
            c["decision"] = "Confirmed" if act == "confirm" else "Rejected"
            old["status"] = c["decision"]
            old["action"] = "View local decision"
            text = (
                c["decision"]
                + " locally · "
                + ", ".join(
                    o["receipt"] + " to " + " + ".join(o["refs"]) for o in old["links"]
                )
                + (" · leaves " + left if left and act == "confirm" else "")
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
            if act in ("exclude", "restore", "vouch"):
                doc = next((d for d in c["docs"] if d["digest"] == body.digest), None)
                if not doc or body.index >= len(doc["rows"]):
                    raise HTTPException(404, "Source row missing")
                row = doc["rows"][body.index]
                place = doc["name"] + " · " + row["where"]
                if act == "vouch":
                    typed = inspect(row)
                    if not typed:
                        raise HTTPException(409, "Every value is already in the source")
                    if not body.note:
                        raise HTTPException(409, "Say how you checked these values")
                    row["vouched"] = True
                    text = f"Vouched for {', '.join(typed)} in {place}"
                else:
                    row["excluded"] = act == "exclude"
                    text = ("Excluded " if row["excluded"] else "Restored ") + place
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
                        return {**c, "notice": doc["name"] + " is already attached"}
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
                    if edits != prev:
                        r.pop("vouched", None)
                    r["edited"] = edits
            if len(c["docs"]) > 40:
                raise ValueError("Limit of 40 documents per case")
            update(c)
            protect(db, c)
            r = c["result"]
            if old and (old["gap"], old["status"]) != (r["gap"], r["status"]):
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
    with reading() as db:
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
    with reading() as db:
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
