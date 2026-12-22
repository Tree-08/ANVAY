# How matching works

The engine is plain Python in [`anvay/engine.py`](../anvay/engine.py). The app, the tests and the benchmark all call the same function. No language model takes part in any decision.

## Steps

1. **Check the records.** Identical copies collapse. Copies that disagree on a material field are flagged, and nothing is matched on them until one is excluded. Case, spacing and spelling variants such as Ltd and Limited are not disagreements.
2. **Settle explicit references.** A payment that names its invoices, or has a buyer advice that does, is settled first. An amount alone can never displace it.
3. **Find what is left.** For a payment without a reference, the engine finds every set of open balances that equals the amount, using at most 14 invoices that could fit.
4. **Compare explanations.** Payments that compete for the same invoices are solved together. If two explanations settle different invoices or payments and their evidence is within three points, neither is selected.
5. **Report.** The result lists links, alternatives, open balances, missing documents, warnings and the next action.

## Match score

The score orders options. It is not a probability and has not been calibrated.

| Evidence | Points |
|---|---:|
| Payer is the buyer, or a relation record connects them | 20 |
| Invoice reference on the payment or the advice | 60 |
| Buyer advice supplied | 10 |
| Documented fee or discount | 5 |
| Amounts agree exactly | 20 |
| Amounts do not agree | −10 |

Dates are not scored. When explanations tie, the closest dates are listed first, and that is all dates do.

## Rules for money

- Amounts are integers in hundredths of a currency unit. Only currency conversion rounds, once, with ties rounded up.
- Cash, fees, discounts, unapplied cash and unpaid balances are separate figures. Cash used plus fees and discounts always equals the explained amount, and explained plus unexplained always equals the selected invoices.
- If a payment covers several invoices and nobody states the split, the group is matched and the split is reported as unknown.
- If several payments overpay one invoice, cash is applied in date order and the excess stays unapplied. If an earlier payment already covers the invoice, the later one may be the same money reported twice, so the case stays ambiguous.
- If equal payments settle equal invoices, they are settled as a group. The pairing on screen is marked as display only.

## Values typed by a person

Each field records where its value came from.

| Origin | Meaning | Counts as evidence |
|---|---|---|
| Read from the document | Taken from a labelled field | Yes |
| Typed, and the document states it | Typed in, and the same value appears in the document text | Yes |
| Chosen by the analyst | A classification such as document kind | Does not affect it |
| Changed | The document says something else | Only after an analyst vouches for it |
| Not in the document | The document does not state it | Only after an analyst vouches for it |

Vouching needs a written reason, which is stored in the timeline and the reports. A fee accepted this way is always shown as vouched, never as documented. Until then a typed fee, advice, rate or relation is ignored, and a typed change to an invoice or payment blocks confirmation.

## Confirming

- **Ready for review** can be confirmed directly.
- **Partially matched** can be confirmed with a reason. The open balance is recorded with the decision.
- Every other status has to be resolved first.

A decision freezes the case. Reopening is recorded, and earlier decisions keep their snapshot.

## Limits

- One exporter, one invoice currency and one payment currency per case.
- Currency conversion covers one payment for one referenced invoice, settled exactly, with a rate dated within 7 days of the payment.
- Sets of five or more invoices are shown as a possibility, never proposed, unless a reference names them.
- A payment with more than 14 invoices that could fit needs a reference. Other payments in the case are not affected.
- 40 competing payments and 20,000 search states per connected group. Beyond that the group is left unmatched with a visible reason.
- A payment that covers several invoices without a stated split reserves all of them, so a second payment towards the same invoices is reported as ambiguous.
