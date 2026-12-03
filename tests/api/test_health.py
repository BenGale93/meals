import importlib.metadata
import shutil
import typing as t

import pytest
from fastapi import status
from httpx import ASGITransport, AsyncClient

from meals.api.health import _version
from meals.constants import DISK_FREE_WARNING_BYTES
from meals.database.session import create_async_db_engine, get_engine

if t.TYPE_CHECKING:
    from pathlib import Path

    from fastapi import FastAPI
    from httpx import Response


class Usage(t.NamedTuple):
    """Stand-in for the value ``shutil.disk_usage`` returns."""

    total: int
    used: int
    free: int


async def get_ready(app: FastAPI) -> Response:
    """Call the readiness probe on the given app."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.get("/health/ready")


@pytest.fixture(autouse=True)
def _clear_version_cache() -> t.Iterator[None]:
    """Keep the cached package version from leaking between tests."""
    _version.cache_clear()
    yield
    _version.cache_clear()


class TestHealthAPI:
    async def test_health(self, client: AsyncClient):
        response = await client.get("/health")

        assert response.status_code == status.HTTP_200_OK
        assert response.json() == {"status": "ok", "message": "Server is running."}

    async def test_ready_reports_ok(self, client: AsyncClient, tmp_path: Path):
        response = await client.get("/health/ready")
        body = response.json()

        assert response.status_code == status.HTTP_200_OK
        assert body["status"] == "ok"
        assert body["version"] == importlib.metadata.version("meals")
        assert body["database"] == {"status": "ok", "detail": None}
        assert body["disk"]["status"] == "ok"
        assert body["disk"]["path"] == str(tmp_path)
        assert body["disk"]["free_bytes"] > 0
        assert body["disk"]["total_bytes"] >= body["disk"]["free_bytes"]
        assert 0 <= body["disk"]["used_percent"] <= 100

    async def test_ready_reports_an_unreachable_database(self, test_app: FastAPI, tmp_path: Path):
        blocked = tmp_path / "blocked"
        blocked.mkdir()
        engine = create_async_db_engine(f"sqlite+aiosqlite:///{blocked}")
        test_app.dependency_overrides[get_engine] = lambda: engine
        try:
            response = await get_ready(test_app)
        finally:
            await engine.dispose()

        body = response.json()

        assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        assert body["status"] == "unavailable"
        assert body["database"] == {"status": "failed", "detail": "database unreachable"}
        assert body["disk"]["status"] == "ok"

    async def test_ready_degrades_on_low_disk_space(self, client: AsyncClient, monkeypatch: pytest.MonkeyPatch):
        usage = Usage(
            total=4 * DISK_FREE_WARNING_BYTES,
            used=3 * DISK_FREE_WARNING_BYTES + 1,
            free=DISK_FREE_WARNING_BYTES - 1,
        )
        monkeypatch.setattr(shutil, "disk_usage", lambda _: usage)

        response = await client.get("/health/ready")
        body = response.json()

        assert response.status_code == status.HTTP_200_OK
        assert body["status"] == "degraded"
        assert body["disk"]["status"] == "degraded"
        assert body["disk"]["free_bytes"] == DISK_FREE_WARNING_BYTES - 1
        assert body["disk"]["used_percent"] == pytest.approx(75.0)

    async def test_ready_reports_an_unreadable_disk(
        self, client: AsyncClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ):
        def raise_oserror(_: Path) -> Usage:
            msg = "no disk"
            raise OSError(msg)

        monkeypatch.setattr(shutil, "disk_usage", raise_oserror)

        response = await client.get("/health/ready")
        body = response.json()

        assert response.status_code == status.HTTP_200_OK
        assert body["status"] == "degraded"
        assert body["disk"]["status"] == "failed"
        assert body["disk"]["path"] == str(tmp_path)
        assert body["disk"]["detail"] == "cannot read disk usage"

    async def test_ready_skips_disk_for_an_in_memory_database(self, test_app: FastAPI):
        engine = create_async_db_engine("sqlite+aiosqlite:///:memory:")
        test_app.dependency_overrides[get_engine] = lambda: engine
        try:
            response = await get_ready(test_app)
        finally:
            await engine.dispose()

        body = response.json()

        assert response.status_code == status.HTTP_200_OK
        assert body["status"] == "ok"
        assert body["disk"] == {
            "status": "skipped",
            "detail": "the database is not a file",
            "path": None,
            "free_bytes": None,
            "total_bytes": None,
            "used_percent": None,
        }

    def test_version_falls_back_when_the_package_is_not_installed(self, monkeypatch: pytest.MonkeyPatch):
        def missing(_: str) -> str:
            raise importlib.metadata.PackageNotFoundError

        monkeypatch.setattr(importlib.metadata, "version", missing)

        assert _version() == "unknown"
