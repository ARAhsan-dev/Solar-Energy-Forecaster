"""FastAPI application entry point.

Run locally with::

    uvicorn app.main:app --reload
"""

from __future__ import annotations

import logging
import threading
from contextlib import asynccontextmanager
from collections.abc import AsyncIterator

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from . import __version__
from .config import get_settings
from .csv_utils import CSVValidationError
from .ml_model import InsufficientDataError
from .routers.api import router
from .services import ModelNotFoundError, get_sample_model
from .weather import WeatherAPIError

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("solar")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Train the sample model in the background so the first request is fast."""
    threading.Thread(target=get_sample_model, daemon=True).start()
    yield


app = FastAPI(
    title="Solar Energy Forecaster API",
    version=__version__,
    description="7-day PV generation forecasts (pvlib + gradient boosting), performance checks and savings.",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origin_list,
    allow_origin_regex=r"https://.*\.vercel\.app",
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(router)


@app.exception_handler(WeatherAPIError)
async def weather_error(_: Request, exc: WeatherAPIError) -> JSONResponse:
    logger.warning("Weather API error: %s", exc)
    return JSONResponse(status_code=503, content={"detail": str(exc)})


@app.exception_handler(CSVValidationError)
async def csv_error(_: Request, exc: CSVValidationError) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": exc.message, "errors": exc.errors})


@app.exception_handler(InsufficientDataError)
async def insufficient_data(_: Request, exc: InsufficientDataError) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": str(exc)})


@app.exception_handler(ModelNotFoundError)
async def model_not_found(_: Request, exc: ModelNotFoundError) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": exc.args[0]})


@app.exception_handler(ValueError)
async def value_error(_: Request, exc: ValueError) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": str(exc)})


@app.get("/", include_in_schema=False)
def root() -> dict[str, str]:
    return {"name": "Solar Energy Forecaster API", "docs": "/docs", "health": "/api/health"}
