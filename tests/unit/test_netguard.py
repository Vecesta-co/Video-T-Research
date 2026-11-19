# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Offline transport and SSRF guard tests (no network access)."""

from __future__ import annotations

import httpx
import pytest

from video_t_research.errors import ConfigurationError, OfflineModeError
from video_t_research.netguard import (
    PinnedHostTransport,
    UrlCheck,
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


def test_pinned_transport_connects_to_the_checked_address(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from video_t_research import netguard as netguard_module

    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["host"] = request.url.host
        seen["host_header"] = request.headers.get("host")
        seen["sni"] = request.extensions.get("sni_hostname")
        seen["path"] = request.url.path
        seen["port"] = request.url.port
        return httpx.Response(200, content=b"ok")

    monkeypatch.setattr(
        netguard_module,
        "validate_fetch_url",
        lambda url, hosts=(): UrlCheck(
            url=url,
            hostname="media.example",
            resolved_ips=("93.184.216.34",),
            allow_listed=False,
        ),
    )
    client = build_http_client(
        AppSettings(offline=False),
        transport=httpx.MockTransport(handler),
        pin_hosts=True,
    )

    response = client.get("https://media.example:8443/clip.mp4?token=1")

    assert response.status_code == 200
    assert seen["host"] == "93.184.216.34"
    assert seen["host_header"] == "media.example:8443"
    assert seen["sni"] == "media.example"
    assert seen["path"] == "/clip.mp4"
    assert seen["port"] == 8443


def test_pinned_transport_preserves_the_raw_path_and_query(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from video_t_research import netguard as netguard_module

    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["raw_path"] = request.url.raw_path
        seen["host"] = request.url.host
        return httpx.Response(200, content=b"ok")

    monkeypatch.setattr(
        netguard_module,
        "validate_fetch_url",
        lambda url, hosts=(): UrlCheck(
            url=url,
            hostname="media.example",
            resolved_ips=("93.184.216.34",),
            allow_listed=False,
        ),
    )
    client = build_http_client(
        AppSettings(offline=False),
        transport=httpx.MockTransport(handler),
        pin_hosts=True,
    )

    # %2F must stay encoded: decoding it would turn one path segment into two.
    encoded = "/a%2Fb/%E2%9C%93?q=1%2F2&x=a%20b"
    client.get(f"https://media.example:8443{encoded}")

    assert seen["host"] == "93.184.216.34"
    assert seen["raw_path"] == encoded.encode("ascii")


def test_pinned_transport_falls_back_to_the_next_checked_address(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from video_t_research import netguard as netguard_module

    attempted: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempted.append(request.url.host)
        if request.url.host == "93.184.216.34":
            raise httpx.ConnectError("unreachable", request=request)
        return httpx.Response(200, content=b"second")

    monkeypatch.setattr(
        netguard_module,
        "validate_fetch_url",
        lambda url, hosts=(): UrlCheck(
            url=url,
            hostname="media.example",
            resolved_ips=("93.184.216.34", "93.184.216.35"),
            allow_listed=False,
        ),
    )
    client = build_http_client(
        AppSettings(offline=False),
        transport=httpx.MockTransport(handler),
        pin_hosts=True,
    )

    response = client.get("http://media.example/clip.mp4")

    assert response.content == b"second"
    assert attempted == ["93.184.216.34", "93.184.216.35"]


def test_pinned_transport_leaves_loopback_and_allow_listed_hosts_alone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from video_t_research import netguard as netguard_module

    def fail(*_args: object, **_kwargs: object) -> UrlCheck:
        raise AssertionError("validation must not run for a trusted local host")

    monkeypatch.setattr(netguard_module, "validate_fetch_url", fail)
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.host)
        return httpx.Response(200, content=b"ok")

    transport = PinnedHostTransport(httpx.MockTransport(handler), allow_hosts=("local.test",))

    transport.handle_request(httpx.Request("GET", "http://127.0.0.1:8000/a.mp4"))
    transport.handle_request(httpx.Request("GET", "http://local.test/a.mp4"))

    assert seen == ["127.0.0.1", "local.test"]


def test_pinned_transport_brackets_an_ipv6_host_header(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from video_t_research import netguard as netguard_module

    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["host_header"] = request.headers.get("host")
        seen["authority"] = request.url.host
        return httpx.Response(200, content=b"ok")

    monkeypatch.setattr(
        netguard_module,
        "validate_fetch_url",
        lambda url, hosts=(): UrlCheck(
            url=url,
            hostname="media.example",
            resolved_ips=("2001:4860:4860::8888",),
            allow_listed=False,
        ),
    )
    client = build_http_client(
        AppSettings(offline=False),
        transport=httpx.MockTransport(handler),
        pin_hosts=True,
    )

    response = client.get("http://media.example/clip.mp4")

    assert response.status_code == 200
    assert seen["host_header"] == "media.example"
    assert seen["authority"] == "2001:4860:4860::8888"


def test_pinned_transport_keeps_brackets_for_an_ipv6_literal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from video_t_research import netguard as netguard_module

    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["host_header"] = request.headers.get("host")
        seen["authority"] = request.url.host
        return httpx.Response(200, content=b"ok")

    monkeypatch.setattr(
        netguard_module,
        "validate_fetch_url",
        lambda url, hosts=(): UrlCheck(
            url=url,
            hostname="2001:4860:4860::8888",
            resolved_ips=("2001:4860:4860::8888",),
            allow_listed=False,
        ),
    )
    client = build_http_client(
        AppSettings(offline=False),
        transport=httpx.MockTransport(handler),
        pin_hosts=True,
    )

    response = client.get("http://[2001:4860:4860::8888]/clip.mp4")

    assert response.status_code == 200
    assert seen["host_header"] == "[2001:4860:4860::8888]"
    assert seen["authority"] == "2001:4860:4860::8888"
