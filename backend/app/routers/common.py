"""Helpers shared by routers that accept multipart uploads."""

from __future__ import annotations

from fastapi import HTTPException, UploadFile
from pydantic import ValidationError

from ..config import get_settings
from ..csv_utils import ParsedGeneration, parse_generation_csv
from ..schemas import SystemConfig


def parse_system_field(system_json: str | None) -> SystemConfig:
    """Parse the ``system`` multipart form field (a JSON-encoded :class:`SystemConfig`)."""
    if not system_json:
        return SystemConfig()
    try:
        return SystemConfig.model_validate_json(system_json)
    except ValidationError as exc:
        problems = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())
        raise HTTPException(status_code=422, detail=f"Invalid system settings: {problems}") from exc


async def read_generation_upload(file: UploadFile) -> ParsedGeneration:
    """Read and validate an uploaded generation CSV (size-limited)."""
    settings = get_settings()
    name = (file.filename or "").lower()
    if name and not name.endswith((".csv", ".txt")):
        raise HTTPException(status_code=415, detail="Please upload a .csv file with columns 'date,kwh'.")
    content = await file.read(settings.max_upload_bytes + 1)
    if len(content) > settings.max_upload_bytes:
        raise HTTPException(
            status_code=413, detail=f"File too large; the limit is {settings.max_upload_bytes // 1024} KB."
        )
    return parse_generation_csv(content, max_rows=settings.max_upload_rows)
