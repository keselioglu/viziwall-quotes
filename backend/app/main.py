import logging
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session

from app import cloudflare_access
from app.config import settings
from app.database import get_db
from app.models import Quotation
from app.pdf import drawing_data_uris, render_quotation_html
from app.routers import auth_router, backup, customers, events, not_included_items, product_types, products, projects, quotations, terms_templates
from app.routers.product_types import ordered_product_types
from app.routers.quotations import _with_relations
from app.schemas.schemas import QuotationOut

app = FastAPI(title="Viziwall Quotes API")

# Frontend and API are served from the same FastAPI process under the same origin
# (admin.viziwall.com), so there's no cross-origin request in production and no CORS
# middleware is needed. The Vite dev server (localhost:5173) talks to a separately
# running backend during local dev, but that's a same-machine convenience, not a
# real cross-origin production case.

OPEN_PATHS = {"/health"}


@app.middleware("http")
async def require_cloudflare_access(request: Request, call_next):
    """Only requests that came through Cloudflare Access with a @viziwall.com Google account get in.
    Cloudflare adds its signed token to every request it lets through; a request to the app's own Railway
    address (or anything else that skips Cloudflare) has none, or a forged one, and is refused."""
    if settings.require_cf_access and request.url.path not in OPEN_PATHS:
        token = request.headers.get(cloudflare_access.JWT_HEADER) or request.cookies.get(cloudflare_access.JWT_COOKIE)
        try:
            cloudflare_access.verified_email(token)
        except cloudflare_access.AccessError as e:
            logging.getLogger("uvicorn.error").warning("Cloudflare gate refused %s %s: %s",
                                                        request.method, request.url.path, e)
            return JSONResponse({"detail": "Sign in through admin.viziwall.com with your Viziwall Google account"},
                                status_code=403)
    return await call_next(request)


app.include_router(auth_router.router, prefix="/api")
app.include_router(customers.router, prefix="/api")
app.include_router(events.router, prefix="/api")
app.include_router(products.router, prefix="/api")
app.include_router(product_types.router, prefix="/api")
app.include_router(quotations.router, prefix="/api")
app.include_router(projects.router, prefix="/api")
app.include_router(terms_templates.router, prefix="/api")
app.include_router(not_included_items.router, prefix="/api")
app.include_router(backup.router, prefix="/api")


@app.get("/health")
def health():
    return {"status": "ok"}


# Short, stable, shareable URL for a quotation's printable view — e.g.
# /quote/vzw-2026-9017 — instead of the app's blob: preview tabs (which
# get a random, single-use URL from the browser, not the server). Must be
# registered before the SPA catch-all below, which would otherwise claim it.
# No app login check here: require_cloudflare_access (above) only lets a request in
# with a valid Cloudflare Access token for a @viziwall.com account, so the URL can
# stay clean with no token param.
@app.get("/quote/{quote_number}")
def view_quotation_by_number(quote_number: str, db: Session = Depends(get_db)):
    quotation = _with_relations(db.query(Quotation)).filter(Quotation.quote_number == quote_number.upper()).first()
    if not quotation:
        raise HTTPException(status_code=404, detail="Quotation not found")

    quotation_out = QuotationOut.model_validate(quotation)
    html_content = render_quotation_html(
        quotation_out, ordered_product_types(db), drawing_data_uris(quotation.drawings),
    )
    return Response(content=html_content, media_type="text/html")


# Serve the built frontend (frontend/dist, copied into the image at build time — see
# Dockerfile). Mounted last so it never shadows the /api/* or /health routes above.
frontend_dist = Path(__file__).resolve().parent.parent / "static"

if frontend_dist.is_dir():
    app.mount("/assets", StaticFiles(directory=frontend_dist / "assets"), name="assets")

    @app.get("/{full_path:path}")
    def spa_fallback(full_path: str):
        # react-router (BrowserRouter) handles routing client-side, so every non-API,
        # non-asset path must still return index.html rather than a 404.
        requested = frontend_dist / full_path
        if full_path and requested.is_file():
            return FileResponse(requested)
        return FileResponse(frontend_dist / "index.html")
