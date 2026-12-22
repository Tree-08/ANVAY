# Two-minute Anvay demonstration

Before presenting, run `.\.venv\Scripts\python.exe -m anvay` from the project in PowerShell. On Linux run `.venv/bin/python -m anvay`. Open [Work queue](http://127.0.0.1:8013). For a fresh run, choose **Reset demo → Reset synthetic cases**. This replaces all changes inside the eleven synthetic cases. Independent local imports are preserved. Keep [charge-100.pdf](../samples/charge-100.pdf) handy.

### 0:00–0:20 | Find the difference

Select **Start demo**. Kesar Textiles received USD 49,850 from Meridian Trading. Three invoices and shipping bills support USD 50,000. Select the centre group on the map to see the buyer’s advice, then **Overview**. Ask where the remaining USD 150 went. A bank charge and a short payment are both possible.

### 0:20–0:55 | Get proof

Select **Request evidence → Simulate bank reply**. The request is local and the reply uses a real synthetic PDF. No email is sent. The totals change to USD 49,850 cash plus USD 150 documented fee, explaining USD 50,000 with zero gap. Select **View deduction source** to show the quoted amount and receipt reference. The charge belongs to the payment group. The invoice-level split is unknown.

Select **Confirm match → PDF report**. The timeline records the decision locally. The report makes no regulatory change.

### 0:55–1:30 | Show when to abstain

Select **Work queue → Narmada Ceramics**. PAY-902 could cover INV-203 alone or INV-201 plus INV-202. Both equal USD 30,000. Neither is selected. Choose **Request evidence → Simulate buyer reply**. Advice names the pair. **Balance check** leaves INV-203 outstanding for USD 30,000. Confirm only if satisfied.

### 1:30–1:55 | Change the evidence

Select **Reset demo → Reset synthetic cases → Start demo → Add evidence**. Drop [charge-100.pdf](../samples/charge-100.pdf), review its fields and choose **Commit reviewed fields**. USD 49,950 is explained and USD 50 stays open. The confirmation action stays unavailable. Repeating the file cannot increase the deduction. For a wrong-reference check, [charge-other.pdf](../samples/charge-other.pdf) names PAY-999 and has no effect.

### 1:55–2:00 | Show the measurement

Select **Performance**. Point out both proposal precision and recall, plus the deliberate search bound. These measurements are synthetic.

## Fallbacks and deeper checks

- All demo advice PDFs contain text. If OCR is unavailable, use **Add evidence** with [charge-150.pdf](../samples/charge-150.pdf) or [advice-902.pdf](../samples/advice-902.pdf) on a fresh case. Neither requires OCR. If using a scan, manually review or transcribe fields.
- **Surat Looms → Evidence** shows a dated FX source. Exclude the FX row to block the conversion. Restore it to recover the USD 1,080 proposal.
- **Veda Engineering → Table** shows the three attributed cash allocations. **Rajkot Castings** has matching cash and a missing bill.
- If the room has no network, the installed app, fonts, samples, parser, OCR and reports run on localhost. The first installation requires internet.
