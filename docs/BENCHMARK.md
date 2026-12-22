# Benchmark

```
python -m anvay.benchmark          # 10,000 payments, writes results/benchmark.json
python -m anvay.benchmark --smoke  # 300 payments, writes results/smoke.json
```

The Performance page reads `results/benchmark.json`.

## Data

A seeded generator writes payments, invoices, shipping bills and supporting documents. Records are shuffled and carry random IDs. The matcher never receives the expected answers. They are compared with its output after matching has finished. The full run uses seed 88219 and the smoke run and tests use seed 417.

The 17 scenarios include direct and unreferenced payments, partial and split payments, bank charges, overpayments, stated splits across invoices, currency conversion, conflicting documents, payments that belong to nobody, and payments that fit more than one set of invoices. Counts are in the results file.

## Two settings

**Separate buyers.** Each scenario has its own buyer, so ledgers are tiny. This checks that each behaviour is right in isolation. It says little about a busy ledger.

**Shared buyers.** Scenarios share 3,000, 1,500, 600 or 60 buyers, so unrelated payments compete for the same invoices. This is the harder and more useful test.

The baseline matches a payment to an invoice when the amount is unique for that buyer and currency.

## Measures

| Measure | Definition |
|---|---|
| Link precision and recall | Correct payment and invoice pairs over proposed pairs and over true pairs, for payments with a known answer |
| Exact allocation coverage | Payments whose cash split is entirely right, over payments with a known split. No proposal counts as a miss |
| Incorrect automatic suggestions | Proposals that differ from the answer, including any proposal for a payment that has none |
| Referenced payments matched | Payments with a reference or advice that were matched correctly |
| Ambiguity deferred | Ambiguous payments that were left open |
| Discrepancy precision and recall | Payments flagged with an open balance or excess, against those that have one |

Link precision looks only at payments with a known answer. Read it together with incorrect suggestions, which also counts proposals for payments that should have none.

## What it does not show

The same team wrote the generator and the engine, and the data is synthetic. The results describe behaviour on this data. They are not a claim about accuracy on real bank records. PDF reading and OCR are not included in the timings or the scores.
