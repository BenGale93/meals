"""Response models for the liveness and readiness probes."""

import typing as t

from pydantic import BaseModel

CheckStatus = t.Literal["ok", "degraded", "failed", "skipped"]
ReadinessStatus = t.Literal["ok", "degraded", "unavailable"]


class Check(BaseModel):
    """The outcome of one readiness check."""

    status: CheckStatus
    detail: str | None = None


class DiskCheck(Check):
    """Disk space on the volume that holds the database."""

    path: str | None = None
    free_bytes: int | None = None
    total_bytes: int | None = None
    used_percent: float | None = None


class ReadinessResponse(BaseModel):
    """The report returned by ``GET /health/ready``."""

    status: ReadinessStatus
    version: str
    database: Check
    disk: DiskCheck


class LivenessResponse(BaseModel):
    """The report returned by ``GET /health``."""

    status: t.Literal["ok"]
    message: str
