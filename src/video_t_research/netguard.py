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

    DNS is resolved now and every returned address is checked.
    :class:`PinnedHostTransport` then connects to one of those exact addresses,
    so a second, hostile DNS answer cannot redirect a direct download. yt-dlp
    resolves names inside its own process and is only covered by the offline
    guard and the size cap.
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


def _format_host(host: str) -> str:
    if ":" in host and not host.startswith("["):
        return f"[{host}]"
    return host


class PinnedHostTransport(httpx.BaseTransport):
    """Connect to the address that was validated, not a second DNS answer.

    ``validate_fetch_url`` resolves a host and rejects private results, but a
    plain client would resolve again when it connects, leaving a rebinding
    window. This transport rewrites the request to the checked IP, keeps the
    original ``Host`` header, and sets TLS ``sni_hostname`` so certificate
    verification still matches the hostname.
    """

    def __init__(
        self,
        transport: httpx.BaseTransport,
        *,
        allow_hosts: tuple[str, ...] = (),
    ) -> None:
        self._transport = transport
        self._allow_hosts = allow_hosts

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if is_loopback_host(host) or _host_matches_allow_list(host, self._allow_hosts):
            return self._transport.handle_request(request)

        check = validate_fetch_url(str(request.url), self._allow_hosts)
        default_port = 443 if request.url.scheme == "https" else 80
        port = request.url.port
        host_header = _format_host(host)
        if port not in (None, default_port):
            host_header = f"{host_header}:{port}"

        errors: list[httpx.TransportError] = []
        for ip in check.resolved_ips:
            authority = _format_host(ip)
            if port not in (None, default_port):
                authority = f"{authority}:{port}"
            target = httpx.URL(f"{request.url.scheme}://{authority}{request.url.raw_path.decode()}")
            headers = request.headers.copy()
            headers["Host"] = host_header
            pinned = httpx.Request(
                method=request.method,
                url=target,
                headers=headers,
                content=request.stream,
                extensions={**request.extensions, "sni_hostname": host},
            )
            try:
                return self._transport.handle_request(pinned)
            except httpx.TransportError as exc:  # try the next checked address
                errors.append(exc)
        if not errors:
            raise httpx.ConnectError("The URL host had no checked address to connect to.")
        raise errors[-1]

    def close(self) -> None:
        self._transport.close()


def build_http_client(
    settings: AppSettings,
    *,
    timeout: float = 120.0,
    transport: httpx.BaseTransport | None = None,
    headers: dict[str, str] | None = None,
    pin_hosts: bool = False,
) -> httpx.Client:
    """Build an httpx client with offline-mode enforcement.

    ``pin_hosts`` is for untrusted URL ingestion: it additionally connects to
    the exact address that :func:`validate_fetch_url` approved.
    """
    base_transport: httpx.BaseTransport = transport or httpx.HTTPTransport()
    if pin_hosts:
        base_transport = PinnedHostTransport(
            base_transport, allow_hosts=tuple(settings.allow_private_hosts)
        )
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
