# Two-minute demonstration

Start the app and open http://127.0.0.1:8013. For a fresh run choose **Reset demo**, then **Reset synthetic cases**. Imported local cases are kept. Have [charge-100.pdf](../samples/charge-100.pdf) ready.

### 0:00 Find the difference

Choose **Start demo**. Kesar Textiles received USD 49,850 from Meridian Trading against three invoices worth USD 50,000. USD 150 is unexplained. It could be a bank charge or a short payment, and Anvay does not guess.

### 0:20 Get proof

Choose **Request evidence**, then **Simulate bank reply**. No email is sent. The reply is a real PDF read by the same parser as an upload. The case now shows USD 49,850 cash plus a USD 150 documented fee.

Choose **View deduction source**. The exact values that prove the fee are highlighted in the document text. Choose **Confirm match**, then **PDF report**.

### 0:55 Know when to stop

Go to the work queue and open **Narmada Ceramics**. USD 30,000 fits INV-203 alone, or INV-201 with INV-202. Both options are shown and neither is selected. There is nothing to confirm or reject. Choose **Request evidence**, then **Simulate buyer reply**. The advice names the pair, and INV-203 stays outstanding.

### 1:30 Change the evidence

Reset, choose **Start demo**, then **Add evidence** and drop in charge-100.pdf. USD 50 stays unexplained. **Confirm match** is not offered. An analyst can only confirm with the USD 50 left open and a written reason.

### 1:50 Show the measurement

Open **Performance** and point to the shared buyers table, including the wrong suggestions column.

## If a judge wants to push it

- **Type in a fee.** Upload any image or unrelated PDF to Kesar Textiles and fill in a USD 150 fee by hand. The case shows **Unverified values** and the USD 150 stays unexplained.
- **Upload the same charge twice.** The second copy is reported as already attached.
- **Use a charge for another payment.** [charge-other.pdf](../samples/charge-other.pdf) names PAY-999 and has no effect.
- **Pay through an agent.** Patan Crafts is in conflict because Delta Freight paid for Bright Goods. Add [relation-909.pdf](../samples/relation-909.pdf) to document the arrangement.
- **Leave a balance open.** Indus Spices was paid USD 7,500 of USD 10,000. Choose **Confirm with open balance**.
- **Remove the exchange rate.** In Surat Looms, exclude the FX row under Evidence. The match is withdrawn.

Every sample PDF contains text, so the demonstration works without OCR and without a network connection.
