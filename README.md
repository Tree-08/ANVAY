# Anvay

An offline cross-border receipt reconciliation prototype for the GIFT IFIH Young Builders’ Program 2.0. Open [the local queue](http://127.0.0.1:8013) and choose **Start demo**. See [two-minute walkthrough](docs/DEMO.md), [architecture review and plan](docs/PLAN.md) and [sample pack](samples/anvay-pack.zip).

Use synthetic documents only. All requests, simulated replies and analyst decisions stay on the local machine. There is no email, banking connection, EDPMS update, filing or regulator approval.

## Start on Windows PowerShell

In the prepared workspace, run the following one command after stopping any existing instance with Ctrl+C.

```powershell
.\.venv\Scripts\python.exe -m anvay
```

For a fresh copy install Python 3.11 or 3.12, uv and Node.js 22.16+ with npm. The first installation needs internet. Node is only needed for building. If using the prepared machine with no system Node, the optional first line below selects the workspace-local Node runtime.

```powershell
if (Test-Path .\.tools\node-v22.16.0-win-x64) { $env:Path = "$PWD\.tools\node-v22.16.0-win-x64;$env:Path" }
uv sync --locked --group ocr
npm.cmd ci
npm.cmd run build
.\.venv\Scripts\python.exe -m anvay
```

## Start on Linux

Use Python 3.11 or 3.12, uv, Node.js 22.16+ and npm.

```bash
uv sync --locked --group ocr
npm ci
npm run build
.venv/bin/python -m anvay
```

For a smaller install omit `--group ocr`. Text PDFs and CSV work without OCR. The UI reports OCR availability and offers manual fields for scans. RapidOCR uses bundled ONNX weights locally, with PDFium rendering scanned pages. Some Linux installations need OpenCV system libraries such as libGL and libglib. There is no hosted OCR service.

The server serves compiled assets and the API at **http://127.0.0.1:8013**. Rebuild after frontend edits and restart after Python changes. SQLite initialises on the first case request in `local/book.sqlite`. Set `ANVAY_DB` to a separate file before launch for another private workspace. **Reset demo** replaces only the eleven synthetic cases, including changes made inside them. **Import files** from the queue creates a separate persistent case. Add subsequent documents inside that case. Local imports survive reset. Data and originals are unencrypted files on this machine.

## Reproduce and verify

Run after building. The browser tests start a temporary isolated API on a free port. On Windows with installed Chrome use the commands below. Without Chrome, omit the environment override and install Chromium with `.\.venv\Scripts\python.exe -m playwright install chromium`.

```powershell
$env:ANVAY_BROWSER = "chrome"
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m anvay.fixtures
.\.venv\Scripts\python.exe -m anvay.benchmark --smoke
.\.venv\Scripts\python.exe -m anvay.benchmark
```

```bash
.venv/bin/python -m playwright install chromium
.venv/bin/python -m pytest -q
.venv/bin/python -m anvay.fixtures
.venv/bin/python -m anvay.benchmark --smoke
.venv/bin/python -m anvay.benchmark
```

The fixture command rebuilds the included files in `samples/`. Use the UI reset to reload them. Tests cover permutations, duplicate transactions, all scenarios, actual PDF and scan extraction, stale approvals, competing reviewers, field corrections, source exclusion, exports, reload, reset, phone and laptop layouts. The two scan tests skip when the optional group is absent.

## Import contract

Use the [pack](samples/anvay-pack.zip) for editable templates, real synthetic PDFs and case CSVs. Upload individual files. Each CSV is UTF-8 with a header including `kind`, one row per record. Mixed CSVs use the union of the columns and blank inapplicable fields. PDF, PNG and JPEG inputs use one record per page, with one labelled value per line such as `Kind: receipt`, `Id: P-8` and `Amount: 345.20`. Use the same labels as the CSV fields. Titles and unlabeled prose do not supply monetary values. The SWIFT-style charge and remittance examples use this labelled layout. Arbitrary bank layouts, MT message syntax, tables embedded in scans and authenticity checks are outside scope.

| kind | fields in addition to kind | interpretation |
|---|---|---|
| invoice | id, exporter, buyer, currency, amount, date, bills | Gross debt. Optional bills lists expected shipping IDs. |
| receipt | id, exporter, payer, currency, amount, date, refs | Net credit. Optional invoice references. |
| bill | id, refs | Shipping evidence for one or more invoices. |
| advice | id, receipt, currency, amount, refs, allocations | Gross instruction. Optional exact cash breakdown such as A=10000\|B=2000. |
| adjustment | id, receipt, currency, amount, type, source | Positive fee or discount reducing debt. Source is the supporting text. |
| fx | id, receipt, currency, base, rate, date, source | Quote currency units per base invoice unit, dated and sourced. |

Use ISO dates, positive decimal strings, and pipes between IDs. Supported currencies are USD, EUR, INR, GBP, AED, SGD, CAD and AUD. Each has two decimal places. Reject overprecision, negative amounts and amounts above 10 billion major units per record. Only FX rounds, once to the nearest minor unit with ties rounded up. FX currently requires one referenced invoice, one receipt and an exact converted settlement. No rate is inferred.

Limits are 4 MB, six PDF pages, 12 MP per scan, 80 CSV rows per file, 40 documents and 200 distinct records per case. The preview shows page or row, original text and extracted fields. Review each value, especially OCR. A staged token expires after 30 minutes. Corrections retain the raw source and field changes. Excluding a row removes it from the active calculation and keeps it available for restoration. Reviewed entries reflect analyst input. The program cannot verify authenticity or arbitrate discrepancies between structured fields and arbitrary prose.

## Architecture and ledger

- `anvay/files.py` reads source bytes. A content digest identifies the original blob. Each field inherits its source document, page or row, and quoted text. `domain.py` parses immutable entries, uppercases IDs, normalises dates, whitespace and party names and supports a small explicit alias list. Identical kind/ID entries collapse. Conflicting values raise an import error. Different payment IDs survive even at equal amounts.
- `engine.py` is pure Python, shared by API, tests and evaluator. A case has one exporter, one invoice currency and one settlement currency. Payer relationships must match a normalised buyer. Bills can support several invoices and vice versa. Missing bills block confirmation without changing money. Receipt-scoped evidence in another currency raises a conflict. An unknown receipt is ignored with a visible note. Conflicting advice or multiple adjustments of the same type for a receipt block selection. A single fee and a separate discount can coexist.
- Explicit references define a candidate set. Without them the matcher uses an amount index and exact subsets of up to four invoices from at most 14 same-party records. It can also consider multiple partial receipts for a lone invoice. It does not guess arbitrary partial subsets. If five positive invoices could fit, the pool overflows or the search exceeds its budget, the case is flagged for review. Supplying references narrows the search.
- Candidates sharing invoices form connected components. A branch-and-bound integer packing solver chooses zero or one option per payment to maximise total match score. The suffix of maximum individual scores bounds remaining gain. Every branch reserves integer invoice capacities. A null option costs zero. Limits are 40 payments and 20,000 visited search nodes per component, with up to four displayed solutions. A deterministic work bound replaces a machine-dependent timeout. Large or incomplete searches abstain.
- Score = 20 for compatible parties, 60 for explicit references, 10 for advice, 5 for documented adjustments, 20 for exact arithmetic or minus 10 for a residual, plus 0–5 for date proximity (one point lost per 30 days of maximum absolute lag). The score ranks options, has no probabilistic interpretation and is uncalibrated. A margin of three points or less leaves the component ambiguous. ID ordering affects display only. A suggestion never auto-confirms.
- Cash x[p,i] is nonnegative and bounded by the receipt. Explicit splits must sum to cash and fit invoice capacities. Single-invoice partials can share remaining capacity. Unattributed multi-invoice groups reserve the entire referenced set exclusively. The sum of their settled amounts is bounded by aggregate debt, so a feasible split exists, but no invoice cash or charge split is asserted. This conservative rule may miss overlapping partial groups. For selected records, net minus unapplied cash plus fees plus discounts equals explained value. Explained plus gap equals selected gross. Outstanding includes untouched invoices in their original currency. Unapplied and outstanding balances are proposal projections until confirmation.
- `api.py` stores one versioned snapshot per case plus original blobs and timestamped events. SQLite BEGIN IMMEDIATE serialises decisions. Matching record IDs are reserved across cases within the demo or import namespace. Confirmation freezes the case and its allocation. A later receipt against remaining debt requires reopening the same case. Reopening is audited and preserves earlier decision snapshots. Rejection freezes the declined proposal until reopening. There is no authenticated reviewer identity, independent ledger posting or immutable external audit store.
- React, TypeScript, Vite, Lucide and React Flow present those projections. PDF and CSV exports are generated server-side from the current case. All assets are local.

### API

Interactive schema at [local API docs](http://127.0.0.1:8013/docs). GET `/api/cases` loads or seeds the queue. GET `/api/cases/{key}` returns records, sources, proposals, alternatives, version and timeline. POST `/api/demo/reset` replaces the demo. POST multipart `file` to `/api/imports` for a preview. POST JSON to `/api/cases/{key}` with `version` and `action`. Use key `new`, empty version and action `import` plus the token and reviewed rows for a new case. Other actions are `correct` (digest and rows), `exclude` or `restore` (digest and zero-based index), `request`, `simulate`, `reconcile`, `confirm`, `reject` and `reopen`. An optional note records context. Errors return a detail string, including HTTP 409 for stale state. GET `/api/cases/{key}/evidence/{digest}`, `/api/cases/{key}/report/pdf`, `/api/cases/{key}/report/csv` and `/api/benchmark` download current artifacts.

## Benchmark

Run `python -m anvay.benchmark` inside the environment. The [full result](results/benchmark.json) includes seed, counts by scenario, hardware, times, limits and both sets of metrics. Performance reads that file. The [300-payment smoke run](results/smoke.json) uses seed 417. Evaluation uses seed 88219. The generator shuffles records, uses opaque IDs, repeated amounts and random dates, generates bills and supporting documents, and writes separate input and truth files under `local/evaluation/`. The evaluator loads truth after both matching calls. Rerunning overwrites these generated files.

The mix includes direct and unreferenced receipts, party portfolios, conflicting evidence, repeated exact amounts, fees, splits, partials, orphan payments, distractors at the net amount, ambiguous one-versus-two sets and five-invoice bundles outside the automatic bound. Counts in the JSON are by payment. Portfolios contain at most five payments, so this tests many small books. It does not establish performance on a single crowded ledger. JSON reading and normalisation are timed separately. PDF and OCR are excluded.

| Metric | Definition |
|---|---|
| Link precision / recall | Correct payment–invoice pairs over proposed / true pairs on uniquely labelled payments. |
| Exact allocation coverage | Entire cash vector correct over payments with labelled cash splits. Abstention counts as a miss. |
| Incorrect suggestions | Payment sets differing from truth, including any selection on ambiguous, conflicting or orphan inputs. |
| Abstention | Payments with no proposal divided by all incoming payments. |
| Unresolved | Unproposed payments or those with a detected gap, also counted by distinct exporter, payer and currency case. |
| Ambiguity deferred | Deliberately ambiguous payments without a proposal divided by all such payments. |
| Discrepancy precision / recall | Detected true cash gaps over detected / labelled gaps. The generated gap cases are single-payment books. Null means no denominator. |

The exact baseline requires a unique invoice and unique receipt of identical amount within exporter, counterparty and currency. It ignores advice and detects no shortfalls. Results describe this generator only. They do not measure customer outcomes or establish production accuracy.

## Deployment

For a local demonstration, build once and run the loopback server. See [deployment notes](docs/DEPLOYMENT.md) for precautions before any public pilot. Nothing is published by this project.
