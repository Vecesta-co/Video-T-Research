# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Offline transport and SSRF guard tests (no network access)."""

from __future__ import annotations

import httpx
import pytest

from video_t_research.errors import ConfigurationError, OfflineModeError
from video_t_research.netguard import (
    build_http_client,
    check_ingest_url,
    is_loopback_host,
    is_public_ip,
    validate_fetch_url,
)
from video_t_research.settings import AppSettings


@pytest.mark.parametrize(
    ("host", "expected"),
    [
        ("localhost", True),
        ("LOCALHOST", True),
        ("api.localhost", True),
        ("127.0.0.1", True),
        ("[::1]", True),
        ("192.168.1.10", False),
        ("example.com", False),
        (None, False),
    ],
)
def test_is_loopback_host(host: str | None, expected: bool) -> None:
    assert is_loopback_host(host) is expected


@pytest.mark.parametrize(
    ("address", "expected"),
    [
        ("8.8.8.8", True),
        ("1.1.1.1", True),
        ("10.0.0.5", False),
        ("127.0.0.1", False),
        ("169.254.1.1", False),
        ("224.0.0.1", False),
        ("0.0.0.0", False),  # noqa: S104 - assertion data, not a bind address
        ("::1", False),
    ],
)
def test_is_public_ip(address: str, expected: bool) -> None:
    assert is_public_ip(address) is expected


def test_validate_fetch_url_rejects_unsafe_shapes() -> None:
    with pytest.raises(ConfigurationError, match="Unsupported URL scheme"):
        validate_fetch_url("file:///etc/passwd")
    with pytest.raises(ConfigurationError, match="credentials"):
        validate_fetch_url("https://user:pass@example.com/video")
    with pytest.raises(ConfigurationError, match="loopback"):
        validate_fetch_url("http://127.0.0.1:8080/video")
    with pytest.raises(ConfigurationError, match="localhost"):
        validate_fetch_url("http://localhost/video")


def test_allow_listed_loopback_is_permitted() -> None:
    check = validate_fetch_url("http://127.0.0.1:8080/video", ("127.0.0.1",))

    assert check.allow_listed is True
    assert check.hostname == "127.0.0.1"
    assert check.resolved_ips == ()


def test_offline_ingest_rejects_public_url_before_dns() -> None:
    settings = AppSettings(offline=True)

    with pytest.raises(OfflineModeError, match=r"example\.com"):
        check_ingest_url("https://example.com/video.mp4", settings)


def test_offline_ingest_allows_loopback() -> None:
    settings = AppSettings(offline=True, allow_private_hosts=["127.0.0.1"])

    check = check_ingest_url("http://127.0.0.1:8000/video.mp4", settings)

    assert check.allow_listed is True


def test_offline_transport_blocks_public_hosts_but_not_loopback() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"path": request.url.path})

    settings = AppSettings(offline=True)
    client = build_http_client(settings, transport=httpx.MockTransport(handler))

    with pytest.raises(OfflineModeError, match=r"example\.com"):
        client.get("https://example.com/api/tags")

    response = client.get("http://127.0.0.1:11434/api/tags")

    assert response.status_code == 200
    assert response.json() == {"path": "/api/tags"}


def test_offline_false_permits_public_hosts() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"host": request.url.host})

    settings = AppSettings(offline=False)
    client = build_http_client(settings, transport=httpx.MockTransport(handler))

    response = client.get("https://example.com/v1/models")

    assert response.json() == {"host": "example.com"}
