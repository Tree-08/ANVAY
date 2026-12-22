<h1 align="center">Anvay</h1>

<p align="center">
  Reconciles cross-border export payments, shows the evidence behind every match,<br>
  and leaves a case open when the evidence is not enough.
</p>

<p align="center">
  <img alt="Status: prototype" src="https://img.shields.io/badge/status-prototype-orange">
  <img alt="Python 3.11 to 3.13" src="https://img.shields.io/badge/python-3.11%20to%203.13-3776ab">
  <img alt="React 19" src="https://img.shields.io/badge/react-19-149eca">
  <img alt="Data: synthetic" src="https://img.shields.io/badge/data-synthetic-6d63d8">
</p>

> [!IMPORTANT]
> **Anvay is a prototype.** It was built for the GIFT IFIH Young Builders' Program 2.0 and runs on synthetic data. It has no banking connection, moves no money, files nothing with a regulator and has no user accounts. Do not use it with real customer documents.

![A case with an unexplained difference of USD 150](docs/images/unexplained-difference.png)

## The problem

An overseas buyer may pay several invoices at once, split a payment, leave out references or lose part of it to bank charges. The exporter has the money, but the bank still needs to know which shipments it belongs to.

For every payment, Anvay answers three questions. Where did the money go? What can we prove? What still needs attention?

## What it does

- **Matches payments to invoices**, including partial, split, grouped and overpaid ones, and simple currency conversion.
- **Shows competing explanations side by side** and selects none of them when the evidence is equal.
- **Traces each value to its source.** The exact text that proves a deduction is highlighted in the document.
- **Separates proof from typing.** A value typed by a person does not count as evidence until someone vouches for it with a written reason.
- **Records decisions.** Confirming, rejecting and reopening are kept in a timeline, and PDF and CSV reports include it.
- **Runs offline.** Text extraction, optional OCR and storage are all local. No AI model decides a match.

## Screenshots

| Work queue | Two explanations, neither selected |
|---|---|
| ![Work queue](docs/images/queue.png) | ![Competing explanations](docs/images/competing-explanations.png) |

| Exact source of a deduction | A fee typed onto a blank image is not counted |
|---|---|
| ![Highlighted source text](docs/images/deduction-source.png) | ![Unverified values](docs/images/unverified-values.png) |

| Confirming with a balance left open | Benchmark results |
|---|---|
| ![Open balance](docs/images/open-balance.png) | ![Performance page](docs/images/performance.png) |

## Getting started

You need Python 3.11 to 3.13, [uv](https://docs.astral.sh/uv/), and Node.js 22 or later.

**Windows PowerShell**

```powershell
git clone https://github.com/Tree-08/ANVAY.git
cd ANVAY
uv sync --locked --group ocr
npm.cmd ci
npm.cmd run build
.\.venv\Scripts\python.exe -m anvay
```

**Linux**

```bash
git clone https://github.com/Tree-08/ANVAY.git
cd ANVAY
uv sync --locked --group ocr
npm ci
npm run build
.venv/bin/python -m anvay
```

Open http://127.0.0.1:8013 and choose **Start demo**. The [demo script](docs/DEMO.md) walks through both main stories in two minutes.

Leave out `--group ocr` for a smaller install. CSV files and text PDFs still work, and scans can be entered by hand. Some Linux systems need the `libgl1` and `libglib2.0-0` packages for OCR.

| Setting | Purpose | Default |
|---|---|---|
| `ANVAY_DB` | Database file | `local/book.sqlite` |
| `ANVAY_HOSTS` | Host names the server answers to, separated by commas | `127.0.0.1,localhost,testserver` |

**Reset demo** restores the eleven synthetic cases and keeps cases you imported yourself.

## Importing documents

Accepted files are CSV, PDF, PNG and JPEG, up to 4 MB, six pages or 80 rows. Every import is previewed before it is saved. The [sample pack](samples/anvay-pack.zip) has templates and example documents.

PDFs and scans need one record per page with labelled lines such as `Amount: 345.20`. CSV files use the same names as column headings, plus `kind`.

| Kind | Fields | Meaning |
|---|---|---|
| `invoice` | id, exporter, buyer, currency, amount, date, bills | Amount owed |
| `receipt` | id, exporter, payer, currency, amount, date, refs | Amount received |
| `bill` | id, refs | Shipping bill for one or more invoices |
| `advice` | id, receipt, currency, amount, refs, allocations | What the buyer says the payment covers |
| `adjustment` | id, receipt, currency, amount, type, source | Fee or discount |
| `fx` | id, receipt, currency, base, rate, date, source | Exchange rate, in payment currency per invoice currency unit |
| `relation` | id, payer, buyer, source | Permission for one company to pay for another |

Dates use `YYYY-MM-DD`. Amounts can be plain or grouped, as in `100,000.00` or `1,00,000.00`. Separate several IDs with `|`, and write a split as `INV-1=1000.00|INV-2=500.00`. Supported currencies are USD, EUR, INR, GBP, AED, SGD, CAD and AUD.

## Results

10,000 generated payments, seed 88219. In the first row every scenario has its own buyer. In the others, scenarios share buyers and unrelated payments compete for the same invoices.

| Buyers | Payments with a reference matched | Link recall | Simple baseline recall | Wrong suggestions | Baseline wrong suggestions |
|---|---:|---:|---:|---:|---:|
| Separate | – | 85.2% | 34.2% | 0 of 8,149 | 1,045 of 4,595 |
| 3,000 shared | 100% | 84.8% | 30.7% | 38 of 8,057 | 1,009 of 4,169 |
| 1,500 shared | 100% | 84.0% | 27.5% | 51 of 7,985 | 949 of 3,787 |
| 600 shared | 100% | 82.9% | 23.0% | 48 of 7,818 | 778 of 3,127 |
| 60 shared | 100% | 74.3% | 13.5% | 3 of 6,926 | 444 of 1,828 |

Payments that are not matched are left open for a person. Wrong suggestions happen when a payment without a reference happens to equal an unrelated open invoice. These figures describe synthetic data and are not a claim about real bank records. See [how the benchmark works](docs/BENCHMARK.md).

## How it is built

| Part | Role |
|---|---|
| [`anvay/domain.py`](anvay/domain.py) | Record types, validation, company names, duplicates |
| [`anvay/files.py`](anvay/files.py) | CSV, PDF and OCR reading, and where each value came from |
| [`anvay/engine.py`](anvay/engine.py) | Matching. See [how matching works](docs/MATCHING.md) |
| [`anvay/api.py`](anvay/api.py) | FastAPI service, decisions and SQLite storage |
| [`anvay/reports.py`](anvay/reports.py) | PDF and CSV reports |
| [`anvay/benchmark.py`](anvay/benchmark.py) | Data generator and evaluation |
| [`src/`](src) | React and TypeScript interface |

With the server running, the API is described at http://127.0.0.1:8013/docs. Every change must name the case version it is based on, so two people cannot confirm the same case with different information.

## Tests

```powershell
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe -m pytest -q
```

On Linux use `.venv/bin/python`. Build the interface first, because the browser tests run the compiled app. To use an installed Chrome instead of downloading Chromium, set `ANVAY_BROWSER=chrome`.

The tests cover both demo stories, each scenario, conservation of money, conflicting decisions, typed evidence, exports, unsafe uploads, keyboard use and phone layout.

## Known limits

- Reads its own labelled layout only, not real bank formats or SWIFT messages.
- Cannot tell whether a document is genuine.
- One exporter and one currency pair per case. Currency conversion handles one payment for one invoice.
- Payments without a reference stay open when more than 14 invoices could fit.
- No sign-in, so the timeline does not prove who made a decision. Files are stored without encryption.

[Deployment notes](docs/DEPLOYMENT.md) list what a hosted version would need first.
