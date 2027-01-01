"""HTTP minimal untuk adapter data. Pesan error tidak pernah memuat query string (bisa berisi API key)."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Callable
from urllib.parse import urlsplit

import httpx

# httpx mencatat URL lengkap (termasuk apiKey) di level INFO.
logging.getLogger("httpx").setLevel(logging.WARNING)

USER_AGENT = "edge-sim-research/0.1 (riset simulasi pribadi)"


class SourceError(RuntimeError):
    def __init__(self, message: str, retry_after: float | None = None):
        super().__init__(message)
        self.retry_after = retry_after  # detik, dari header Retry-After


@dataclass
class Reply:
    text: str
    headers: dict[str, str] = field(default_factory=dict)


Fetch = Callable[..., Reply]  # fetch(url, *, headers=None, params=None, json_body=None)


def http_fetch(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    params: dict[str, Any] | None = None,
    json_body: Any = None,
    timeout: float = 30.0,
) -> Reply:
    parts = urlsplit(url)
    where = f"{parts.netloc}{parts.path}"
    merged = {"User-Agent": USER_AGENT, **(headers or {})}
    try:
        if json_body is None:
            response = httpx.get(url, headers=merged, params=params, timeout=timeout, follow_redirects=True)
        else:
            response = httpx.post(url, headers=merged, params=params, json=json_body, timeout=max(timeout, 300.0))
    except httpx.HTTPError as exc:
        raise SourceError(f"{type(exc).__name__} saat mengakses {where}") from None
    if response.status_code >= 400:
        wait = response.headers.get("retry-after", "")
        raise SourceError(f"HTTP {response.status_code} dari {where}", float(wait) if wait.isdigit() else None)
    return Reply(response.text, {k.lower(): v for k, v in response.headers.items()})
