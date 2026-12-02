"""Server-rendered pages. The dashboard is a single static HTML file whose
JavaScript calls the JSON API on the same server."""

from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

router = APIRouter(include_in_schema=False)

_DASHBOARD = Path(__file__).parent / "dashboard.html"


@router.get("/", response_class=HTMLResponse)
def dashboard() -> HTMLResponse:
    # Read on each request so edits show up without restarting the server.
    return HTMLResponse(_DASHBOARD.read_text(encoding="utf-8"))
