# Anvay implementation plan

## Architecture review

FastAPI + SQLite and a compiled React application fit one offline analyst station. Use a single loopback origin and no background external services. React Flow handles navigation. Accounting stays in Python. SQLite snapshots with a revision token and BEGIN IMMEDIATE make whole-case decisions atomic. A separate local import space survives resetting the disposable demo. Reserve IDs across cases in each space, including unconfirmed records, to prevent double use. This stricter rule means a new payment against old balances belongs in the original case after explicit reopening.

Risks in the initial design and mitigations

- A weighted winner can hide another valid solution. Enumerate feasible assignments per connected component with a deterministic work budget, compare distinct sets, and abstain on a narrow margin or incomplete search. Keep a null assignment. No statistical confidence claims.
- A many-to-many ledger can imply unsupported detail. Reserve disjoint group capacity when splits are unknown and only show scalar edges for attributable cash. Check both sides of conservation independently. Treat bills as evidence and separate FX from cash.
- A favourable benchmark can leak truth or hide abstention. Generate random opaque IDs, shuffle, keep truth outside engine inputs, time matching separately, and evaluate the baseline on the same population.
- Parsing is untrusted. Stage documents before canonicalisation, make edits attributable, store originals and locators, and validate deduplication and version on commit. Prefer explicit layouts over free-form guesses.
- Local simulations cannot establish authenticity or production access controls. Label roles, synthetic records and scope. Keep deployment private.

## Execution and gates

1. Implement typed normalisation, fixture generator, deterministic candidate search, constrained allocation, API and case summary. Exercise both stories, counterfactual fees, duplicate and conservation tests.
2. Wire React queue, interactive graph and table, alternatives, evidence, requests, audit, atomic decisions, reopen and reports. Check reload and conflicts.
3. Integrate staged CSV, labelled PDF and optional local OCR, manual correction, sample pack and additional independent scenarios. Test unseen inputs, failed imports, export and corrections.
4. Run seeded smoke and 10,000-payment evaluation. Inspect desktop and phone views, run Playwright, typecheck, build and verify a clean install. Document reproducibility, demonstration clicks and limits.
