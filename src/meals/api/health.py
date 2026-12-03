"""Liveness and readiness probes.

``GET /health`` answers whether the process is running. It performs no I/O, so a slow or
unreachable database cannot make a deploy or a candidate promotion look failed; the deploy
scripts poll it. ``GET /health/ready`` reports database connectivity, the installed version, and
free space on the volume that holds the database. It returns 503 only when the database cannot
be reached: a full SD card degrades the report without failing a health check.
"""

import functools
import importlib.metadata
import logging
import shutil
import typing as t
from pathlib import Path

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine

from meals.constants import DISK_FREE_WARNING_BYTES
from meals.database.session import get_engine
from meals.schemas import (
    Check,
    CheckStatus,
    DiskCheck,
    LivenessResponse,
    ReadinessResponse,
    ReadinessStatus,
)

logger = logging.getLogger("meals.health")

router = APIRouter(tags=["health"])

EngineDep = t.Annotated[AsyncEngine, Depends(get_engine)]


@functools.cache
def _version() -> str:
    """Return the installed package version, or ``unknown`` when it is not installed."""
    try:
        return importlib.metadata.version("meals")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


async def _check_database(engine: AsyncEngine) -> Check:
    """Run a trivial query on a fresh connection."""
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
    except SQLAlchemyError, OSError:
        logger.warning("Database readiness check failed", exc_info=True)
        return Check(status="failed", detail="database unreachable")
    return Check(status="ok")


def _database_directory(engine: AsyncEngine) -> Path | None:
    """Return the directory that holds the SQLite file, if the engine uses one."""
    database = engine.url.database
    if not database or database == ":memory:":
        return None
    return Path(database).parent


def _check_disk(engine: AsyncEngine) -> DiskCheck:
    """Report free space on the volume that holds the database."""
    directory = _database_directory(engine)
    if directory is None:
        return DiskCheck(status="skipped", detail="the database is not a file")
    try:
        usage = shutil.disk_usage(directory)
    except OSError:
        logger.warning("Disk readiness check failed for %s", directory, exc_info=True)
        return DiskCheck(status="failed", path=str(directory), detail="cannot read disk usage")
    disk_status: CheckStatus = "degraded" if usage.free < DISK_FREE_WARNING_BYTES else "ok"
    return DiskCheck(
        status=disk_status,
        path=str(directory),
        free_bytes=usage.free,
        total_bytes=usage.total,
        used_percent=round(usage.used / usage.total * 100, 1),
    )


@router.get("/health", response_model=LivenessResponse)
async def health() -> LivenessResponse:
    """Report that the server is running."""
    return LivenessResponse(status="ok", message="Server is running.")


@router.get("/health/ready", response_model=ReadinessResponse)
async def readiness(engine: EngineDep, response: Response) -> ReadinessResponse:
    """Report database connectivity, the app version, and disk space."""
    database = await _check_database(engine)
    disk = _check_disk(engine)

    readiness_status: ReadinessStatus
    if database.status == "failed":
        readiness_status = "unavailable"
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    elif disk.status in {"degraded", "failed"}:
        readiness_status = "degraded"
    else:
        readiness_status = "ok"

    return ReadinessResponse(status=readiness_status, version=_version(), database=database, disk=disk)
