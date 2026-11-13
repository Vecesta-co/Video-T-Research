# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Network guards for offline mode and URL ingestion.

All HTTP providers use :func:`build_http_client`, whose transport rejects
non-loopback requests when offline mode is enabled. URL ingestion additionally
requires a public http(s) destination unless the host is explicitly allow-listed.
"""

from __future__ import annotations

import ipaddress
import socket
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx

from video_t_research import __version__
from video_t_research.errors import ConfigurationError, OfflineModeError
from video_t_research.settings import AppSettings

USER_AGENT = f"Video-T-Research/{__version__}"


def is_loopback_host(host: str | None) -> bool:
    """Return whether ``host`` is localhost or a loopback IP literal."""
    if not host:
        return False
    cleaned = host.strip().strip("[]").lower()
    if cleaned == "localhost" or cleaned.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(cleaned).is_loopback
    except ValueError:
        return False


def is_public_ip(value: str) -> bool:
    """Return whether an IP is globally routable.

    ``is_global`` is required because the narrower flags miss shared address
    space (100.64.0.0/10), benchmarking ranges (198.18.0.0/15), and other
    special-use blocks that ``is_private`` still reports as public.
    """
    address = ipaddress.ip_address(value)
    return address.is_global and not (
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_multicast
        or address.is_reserved
        or address.is_unspecified
    )


@dataclass(frozen=True)
class UrlCheck:
    """Validated URL details used for diagnostics and tests."""

    url: str
    hostname: str
    resolved_ips: tuple[str, ...]
    allow_listed: bool


def _host_matches_allow_list(hostname: str, allow_hosts: tuple[str, ...]) -> bool:
    cleaned = hostname.strip().strip("[]").lower()
    for entry in allow_hosts:
        candidate = entry.strip().strip("[]").lower()
        if not candidate:
            continue
        if candidate == cleaned:
            return True
    return False


def validate_fetch_url(url: str, allow_hosts: tuple[str, ...] = ()) -> UrlCheck:
    """Validate an http(s) URL and block private/link-local destinations.

    DNS is resolved now and every returned address is checked. This reduces the
    obvious SSRF surface, though it cannot fully eliminate DNS rebinding; the
    downloader is still treated as untrusted.
    """
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"}:
        raise ConfigurationError(
            f"Unsupported URL scheme {parts.scheme!r}.",
            hint=(
                "Only http:// and https:// URLs are supported; file:// and local "
                "paths are not fetched."
            ),
        )
    if parts.username or parts.password:
        raise ConfigurationError("URLs with embedded credentials are not allowed.")
    hostname = parts.hostname
    if not hostname:
        raise ConfigurationError("The URL does not include a hostname.")

    allowed = _host_matches_allow_list(hostname, allow_hosts)
    if allowed:
        return UrlCheck(url=url, hostname=hostname, resolved_ips=(), allow_listed=True)

    if is_loopback_host(hostname):
        raise ConfigurationError(
            f"Refusing to fetch loopback host {hostname!r}.",
            hint="Add the host to allow_private_hosts in Settings if this is intentional.",
        )
    try:
        resolved = socket.getaddrinfo(hostname, parts.port or 443, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ConfigurationError(f"Could not resolve URL host {hostname!r}: {exc}") from exc

    ips = tuple(sorted({str(info[4][0]) for info in resolved}))
    if not ips:
        raise ConfigurationError(f"URL host {hostname!r} did not resolve to an address.")
    blocked = [ip for ip in ips if not is_public_ip(ip)]
    if blocked:
        raise ConfigurationError(
            f"Refusing to fetch {hostname!r}: it resolves to a private or special-use address.",
            hint=(
                "Add the host to allow_private_hosts in Settings only if you trust the destination."
            ),
        )
    return UrlCheck(url=url, hostname=hostname, resolved_ips=ips, allow_listed=False)


class OfflineGuardTransport(httpx.BaseTransport):
    """httpx transport that enforces offline mode for non-loopback hosts."""

    def __init__(self, transport: httpx.BaseTransport, *, offline: bool) -> None:
        self._transport = transport
        self._offline = offline

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        if self._offline and not is_loopback_host(request.url.host):
            raise OfflineModeError(request.url.host or "unknown host")
        return self._transport.handle_request(request)

    def close(self) -> None:
        self._transport.close()


def build_http_client(
    settings: AppSettings,
    *,
    timeout: float = 120.0,
    transport: httpx.BaseTransport | None = None,
    headers: dict[str, str] | None = None,
) -> httpx.Client:
    """Build an httpx client with offline-mode enforcement."""
    base_transport: httpx.BaseTransport = transport or httpx.HTTPTransport()
    guarded = OfflineGuardTransport(base_transport, offline=settings.offline)
    all_headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if headers:
        all_headers.update(headers)
    return httpx.Client(
        transport=guarded,
        timeout=httpx.Timeout(timeout, connect=10.0),
        follow_redirects=False,
        headers=all_headers,
    )


def check_ingest_url(url: str, settings: AppSettings) -> UrlCheck:
    """Validate a user-supplied URL against offline mode and SSRF rules."""
    if settings.offline and not is_loopback_host(urlsplit(url).hostname):
        raise OfflineModeError(urlsplit(url).hostname or "unknown host")
    return validate_fetch_url(url, tuple(settings.allow_private_hosts))


def response_json(response: httpx.Response) -> dict[str, Any]:
    """Parse a JSON object response and raise a readable error otherwise."""
    try:
        payload = response.json()
    except ValueError as exc:
        raise ConfigurationError(
            f"Provider returned non-JSON data (HTTP {response.status_code})."
        ) from exc
    if not isinstance(payload, dict):
        raise ConfigurationError("Provider returned a JSON value that is not an object.")
    return payload
