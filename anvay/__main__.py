"""Serve the compiled local prototype."""

import uvicorn
from .fixtures import ROOT

if not (ROOT / "dist" / "index.html").is_file():
    raise SystemExit("Build the interface with npm run build first.")
uvicorn.run("anvay.api:app", host="127.0.0.1", port=8013, access_log=False)
