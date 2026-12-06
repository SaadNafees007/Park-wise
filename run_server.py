"""Single entry point to run the ParkWise server."""

from __future__ import annotations

import uvicorn

from parkwise.api.app import create_app

app = create_app()

if __name__ == "__main__":
    uvicorn.run("run_server:app", host="127.0.0.1", port=8000, reload=False)
