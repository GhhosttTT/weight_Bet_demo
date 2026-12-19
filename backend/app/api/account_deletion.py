"""Same-origin web entry point for account deletion outside the mobile app."""
from html import escape
from pathlib import Path
import secrets

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from app.config import settings


router = APIRouter()
PAGE = Path(__file__).resolve().parents[2] / "web" / "delete-account.html"


@router.get("/delete-account", response_class=HTMLResponse, include_in_schema=False)
def delete_account_page():
    nonce = secrets.token_urlsafe(24)
    client_id = settings.GOOGLE_WEB_CLIENT_ID.strip()
    google = " https://accounts.google.com/gsi/" if client_id else ""
    frame_src = google.strip() or "'none'"
    csp = (
        "default-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'; "
        f"script-src 'nonce-{nonce}'{google}; style-src 'nonce-{nonce}'{google}; "
        f"connect-src 'self'{google}; frame-src {frame_src}"
    )
    html = PAGE.read_text(encoding="utf-8").replace("{{nonce}}", nonce)
    return HTMLResponse(
        html.replace("{{google_id}}", escape(client_id, quote=True)),
        headers={"Content-Security-Policy": csp, "Cache-Control": "no-store"},
    )
