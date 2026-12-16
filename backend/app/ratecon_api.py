"""Upload a rate confirmation PDF and get a reviewable draft (ADR 0013). Nothing is stored."""

from typing import Any

from fastapi import APIRouter, Request

from app.auth import Writer
from app.errors import ApiError
from app.permissions import can_write
from app.ratecon import MAX_BYTES, RateconRejected, extract_text, parse_ratecon

router = APIRouter(prefix="/api/v1/ratecons", tags=["Rate confirmations"])


@router.post("/parse")
async def parse(request: Request, principal: Writer) -> dict[str, Any]:
    if not can_write(principal.roles, "shipments"):
        raise ApiError(403, "ROLE_FORBIDDEN", "Your role cannot create shipments.")
    if request.headers.get("content-type", "").split(";")[0].strip() != "application/pdf":
        raise ApiError(415, "PDF_REQUIRED", "Upload the rate confirmation as a PDF file.")
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_BYTES:
        raise ApiError(413, "PDF_TOO_LARGE", "The PDF is larger than 4 MB.")
    data = await request.body()
    try:
        text = extract_text(data)
    except RateconRejected as error:
        raise ApiError(422, "PDF_UNREADABLE", str(error)) from None
    draft = parse_ratecon(text)
    return {"draft": draft, "pages_text_chars": len(text), "stored": False}
