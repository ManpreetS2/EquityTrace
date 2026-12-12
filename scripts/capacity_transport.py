"""Offline SEC transport for the capacity adapter: serves pinned bytes only and blocks every
other connection.

The production `SecClient` runs unchanged on top of this `httpx.BaseTransport`, so HTTP
decoding, JSON parsing, archive
fetching and archive merging are exercised for real. Nothing is fetched from the network, and
any URL that was not
registered fails the run instead of returning a made-up response.
"""

from __future__ import annotations

import gzip
import socket
from collections.abc import Iterator
from contextlib import contextmanager
from unittest.mock import patch

import httpx

from equitytrace.sec.client import (
    COMPANY_FACTS_URL,
    COMPANY_TICKERS_URL,
    SUBMISSIONS_ARCHIVE_BASE,
    SUBMISSIONS_URL,
)


class UnregisteredUrl(RuntimeError):
    """The production code requested a URL that no pinned response covers."""


class OfflineSecTransport(httpx.BaseTransport):
    """Serve registered URL -> bytes. `gzip_encode` serves gzip entities so httpx's decoder is
    exercised."""

    def __init__(self, *, gzip_encode: bool = True, pre_encoded: bool = False) -> None:
        """`pre_encoded` serves the registered bytes AS the gzip entity (as a network body would
        arrive), so a separate worker process holds only the encoded bytes and never both forms."""
        self._responses: dict[str, bytes] = {}
        self._gzip = gzip_encode and not pre_encoded
        self._pre_encoded = pre_encoded
        self.requested: list[str] = []

    def register(self, url: str, body: bytes) -> None:
        self._responses[url] = body

    def register_issuer(
        self, cik: str, primary: bytes, facts: bytes, archives: dict[str, bytes]
    ) -> None:
        self.register(SUBMISSIONS_URL.format(cik=cik), primary)
        self.register(COMPANY_FACTS_URL.format(cik=cik), facts)
        for name, body in archives.items():
            self.register(f"{SUBMISSIONS_ARCHIVE_BASE}{name}", body)

    def register_ticker_map(self, body: bytes) -> None:
        self.register(COMPANY_TICKERS_URL, body)

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.requested.append(url)
        body = self._responses.get(url)
        if body is None:
            raise UnregisteredUrl(f"No pinned response for {url}")
        headers = {"Content-Type": "application/json"}
        if self._gzip:
            body = gzip.compress(body, compresslevel=1, mtime=0)
            headers["Content-Encoding"] = "gzip"
        elif self._pre_encoded:
            headers["Content-Encoding"] = "gzip"
        return httpx.Response(200, headers=headers, content=body, request=request)


@contextmanager
def network_blocked() -> Iterator[None]:
    """Refuse any real socket connection while the adapter runs (the mock transport never opens
    one)."""

    def refuse(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("Network access is blocked during offline capacity qualification")

    with (
        patch.object(socket.socket, "connect", refuse),
        patch.object(socket.socket, "connect_ex", refuse),
        patch.object(socket, "create_connection", refuse),
        patch.object(socket, "getaddrinfo", refuse),
    ):
        yield
