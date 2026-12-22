# Deployment boundaries

For an in-person demonstration use the loopback process in the [README](../README.md). Bring a laptop with the dependencies, production build and samples installed. Verify the queue and save a copy of the sample pack ahead of time. Do not use real customer documents.

## Optional hosted demonstration design

No public deployment was made. The included server is a single private analyst workspace. Do not expose its shared database or upload endpoint directly.

1. Build the Vite assets in a clean Node environment and install locked Python runtime dependencies. Package the assets, application, samples and measured benchmark together. Exclude local data, ground truth, tests, caches, credentials and workstation tools.
2. Use an authenticated HTTPS gateway. Provision a short-lived isolated process and writable volume per visitor, set a unique ANVAY_DB and set ANVAY_HOSTS to the public host name, route each session only to its own process, and destroy both on expiry. Keep shared assets read-only. Deny outbound network access.
3. For synthetic-only access, disable arbitrary uploads at the gateway and application boundary. Provide a server allowlist of included fixtures and reject modified content or free-form corrections in hosted mode. Keep full upload demonstrations on the private machine. Limit request sizes, CPU, memory, concurrency, request duration and session lifetime. Avoid logging request bodies or extracted fields.
4. Before sharing, verify session separation with simultaneous browsers, test reset and expiration, inspect the downloadable reports and confirm the hosted version cannot ingest personal data. Arrange a separate security and privacy review for any pilot handling customer material.

Production use would also require authenticated roles, protected document storage, durable accounting integration, independent audit retention, parser isolation, broader validation on unseen records, and an institution-approved operating process.
