"""Client for the pyvcontrol REST API (Optolink bridge of a Viessmann Vitotronic 200 WO1C).

Endpoints used:
  GET  info           device identification (0x00F8) and API settings
  GET  commands       command definitions incl. metadata (unit, measurement, access mode, limits)
  GET  commands/all   all active values plus weekly energy (takes about 7 s)
  PUT  command/<name> write a value, body {"value": ...}

The API serves one Optolink interface. Requests of this client are sent one after another;
if another client holds the interface, the API answers 503 with status "busy" and Retry-After.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import aiohttp

_LOGGER = logging.getLogger(__name__)

# /commands/all takes about 7 s; the API waits up to serial_lock_timeout (30 s) for a busy interface
REQUEST_TIMEOUT = 45
# retries after a "busy" answer, waiting Retry-After seconds in between
BUSY_RETRIES = 1
DEFAULT_RETRY_AFTER = 5


class VitocalApiError(Exception):
    """Base class for errors of the pyvcontrol API."""


class VitocalApiConnectionError(VitocalApiError):
    """API not reachable or heating not answering (HTTP 503 without busy, timeout, network)."""


class VitocalApiBusy(VitocalApiConnectionError):
    """The Optolink interface was busy with another request; nothing was sent to the heating."""


class VitocalApiAuthError(VitocalApiError):
    """Token missing or wrong (HTTP 401)."""


class VitocalApiValueError(VitocalApiError):
    """The API rejected a value before sending it (HTTP 400) or the command is not writable (403)."""


class VitocalApiVerifyError(VitocalApiError):
    """The heating confirmed the write, but reading back gave a different value (HTTP 502)."""


class VitocalApiClient:
    """Talks to one pyvcontrol API instance."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        host: str,
        port: int,
        base_path: str,
        token: str | None = None,
    ) -> None:
        path = "/" + base_path.strip("/") + "/"
        self._base_url = f"http://{host}:{port}{path}"
        self._session = session
        self._token = token or None
        # one request at a time: polling and writing must not compete for the interface
        self._lock = asyncio.Lock()

    @property
    def base_url(self) -> str:
        return self._base_url

    async def info(self) -> dict[str, Any]:
        return await self._request("GET", "info")

    async def commands(self) -> list[dict[str, Any]]:
        return await self._request("GET", "commands")

    async def read_all(self) -> dict[str, dict[str, Any]]:
        return await self._request("GET", "commands/all")

    async def write(self, command: str, value: Any) -> dict[str, Any]:
        """Writes a value. Returns the API response with value, previous and changed."""
        return await self._request("PUT", f"command/{command}", {"value": value})

    async def _request(self, method: str, path: str, body: dict | None = None) -> Any:
        headers = {"Authorization": f"Bearer {self._token}"} if self._token else {}
        url = self._base_url + path
        async with self._lock:
            for attempt in range(BUSY_RETRIES + 1):
                try:
                    async with self._session.request(
                        method,
                        url,
                        json=body,
                        headers=headers,
                        timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT),
                    ) as resp:
                        try:
                            data = await resp.json(content_type=None)
                        except ValueError:
                            data = None
                        status = resp.status
                        retry_after = resp.headers.get("Retry-After")
                except TimeoutError as err:
                    raise VitocalApiConnectionError(f"Timeout after {REQUEST_TIMEOUT}s: {method} {url}") from err
                except aiohttp.ClientError as err:
                    raise VitocalApiConnectionError(f"{method} {url}: {err}") from err

                message = data.get("message") if isinstance(data, dict) else None
                if status == 503 and isinstance(data, dict) and data.get("status") == "busy":
                    wait = _retry_after_seconds(retry_after)
                    if attempt < BUSY_RETRIES:
                        _LOGGER.debug("Optolink busy, retrying %s %s in %ss", method, path, wait)
                        await asyncio.sleep(wait)
                        continue
                    raise VitocalApiBusy(message or "Optolink interface busy")
                return _check(status, data, message, method, url)
        raise VitocalApiBusy("Optolink interface busy")  # not reached


def _retry_after_seconds(header: str | None) -> float:
    try:
        return max(0.0, min(float(header), 30.0)) if header is not None else DEFAULT_RETRY_AFTER
    except ValueError:
        return DEFAULT_RETRY_AFTER


def _check(status: int, data: Any, message: str | None, method: str, url: str) -> Any:
    """Maps HTTP status codes of the pyvcontrol API to exceptions."""
    if status == 200:
        return data
    detail = message or f"HTTP {status}"
    if status == 401:
        raise VitocalApiAuthError(detail)
    if status in (400, 403, 404):
        raise VitocalApiValueError(detail)
    if status == 502:
        raise VitocalApiVerifyError(detail)
    if status == 503:
        exception = data.get("exception") if isinstance(data, dict) else None
        raise VitocalApiConnectionError(f"{detail}: {exception}" if exception else detail)
    raise VitocalApiError(f"{method} {url}: {detail}")
