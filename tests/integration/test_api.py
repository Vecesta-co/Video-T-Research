# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Local API integration tests: upload, progress SSE, evidence, and chat."""

from __future__ import annotations

import json
import os
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from video_t_research.pipeline.upload import UploadSession
from video_t_research.server.app import create_app
from video_t_research.settings import AppSettings, Profile

PROJECT_SAMPLE = Path(__file__).resolve().parents[2] / "samples" / "sample.mp4"


@dataclass(frozen=True)
class Workbench:
    """A live API client with one fully processed job."""

    client: TestClient
    settings: AppSettings
    job_id: str
    script: dict[str, Any]
    report: dict[str, Any]


def _read_sse(response: Any) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    name = ""
    data: list[str] = []
    for line in response.iter_lines():
        if line.startswith("event: "):
            name = line[len("event: ") :]
        elif line.startswith("data: "):
            data.append(line[len("data: ") :])
        elif not line and name:
            events.append((name, json.loads("\n".join(data))))
            name = ""
            data = []
    return events


@pytest.fixture(scope="module")
def workbench(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Workbench]:
    """Upload the sample, process it, and keep the client alive for the module."""
    if not PROJECT_SAMPLE.is_file():
        pytest.skip("samples/sample.mp4 is missing; run scripts/make_fixture_video.py")
    root = tmp_path_factory.mktemp("api")
    settings = AppSettings(
        config_file=root / "config" / "config.json",
        data_dir=root / "data",
        profile=Profile.LITE,
        offline=True,
    )
    settings.ensure_directories()
    payload = PROJECT_SAMPLE.read_bytes()
    app = create_app(settings)
    with TestClient(app) as client:
        created = client.post(
            "/api/uploads",
            json={"filename": "sample.mp4", "size": len(payload)},
        )
        assert created.status_code == 201, created.text
        upload_id = created.json()["upload_id"]
        split = len(payload) // 2
        first = client.patch(
            f"/api/uploads/{upload_id}",
            content=payload[:split],
            headers={"X-Upload-Offset": "0"},
        )
        assert first.status_code == 200, first.text
        assert first.json()["offset"] == split
        second = client.patch(
            f"/api/uploads/{upload_id}",
            content=payload[split:],
            headers={"X-Upload-Offset": str(split)},
        )
        assert second.status_code == 200, second.text
        assert second.json()["complete"] is True

        completed = client.post(f"/api/uploads/{upload_id}/complete?profile=lite")
        assert completed.status_code == 201, completed.text
        job_id = completed.json()["job_id"]

        deadline = time.monotonic() + 90.0
        status: dict[str, Any] = completed.json()
        while time.monotonic() < deadline:
            polled = client.get(f"/api/jobs/{job_id}")
            assert polled.status_code == 200
            status = polled.json()
            if status["status"] in {"done", "failed", "cancelled"}:
                break
            time.sleep(0.2)
        assert status["status"] == "done", status

        script = client.get(f"/api/jobs/{job_id}/script")
        report = client.get(f"/api/jobs/{job_id}/report")
        assert script.status_code == 200, script.text
        assert report.status_code == 200, report.text
        yield Workbench(
            client=client,
            settings=settings,
            job_id=job_id,
            script=script.json(),
            report=report.json(),
        )


def test_health_hardware_and_settings_payloads(workbench: Workbench) -> None:
    client = workbench.client

    health = client.get("/api/health")
    hardware = client.get("/api/hardware")
    settings = client.get("/api/settings")

    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert health.json()["fake_providers"] is True
    assert hardware.status_code == 200
    assert "recommended_profile" in hardware.json()
    assert settings.status_code == 200
    payload = settings.json()
    assert payload["profile"] == "lite"
    assert set(payload["slots"]) == {"stt", "vision", "reasoning", "embedding"}
    assert payload["fake_providers"] is True
    providers = {provider["name"] for provider in payload["providers"]}
    assert {"fake", "ollama", "openai", "gemini", "deepseek"} <= providers


def test_settings_update_and_provider_checks(workbench: Workbench) -> None:
    client = workbench.client

    updated = client.put(
        "/api/settings",
        json={
            "profile": "lite",
            "offline": True,
            "allow_private_hosts": [],
            "slots": {"reasoning": {"provider": "fake", "model": "fake-chat"}},
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["slots"]["reasoning"]["model"] == "fake-chat"

    for slot in ("stt", "vision", "reasoning", "embedding"):
        response = client.post("/api/providers/test", json={"slot": slot})
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["ok"] is True, body
        assert body["provider"] == "fake"


def test_url_ingest_settings_are_opt_in_and_validated(workbench: Workbench) -> None:
    client = workbench.client

    payload = client.get("/api/settings").json()
    assert payload["yt_dlp_cookies_from_browser"] is None
    assert payload["yt_dlp_js_runtime"] == "auto"

    updated = client.put(
        "/api/settings",
        json={"yt_dlp_cookies_from_browser": "firefox", "yt_dlp_js_runtime": "node"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["yt_dlp_cookies_from_browser"] == "firefox"
    assert updated.json()["yt_dlp_js_runtime"] == "node"

    rejected = client.put(
        "/api/settings",
        json={"yt_dlp_cookies_from_browser": "chrome; rm -rf /"},
    )
    assert rejected.status_code == 400

    cleared = client.put("/api/settings", json={"yt_dlp_cookies_from_browser": ""})
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["yt_dlp_cookies_from_browser"] is None


def test_api_keys_are_write_only(workbench: Workbench) -> None:
    client = workbench.client
    secret = "sk-test-supersecret-value-1234567890"  # noqa: S105 - fake credential

    stored = client.post(
        "/api/settings/keys",
        json={"provider": "openai", "key": secret},
    )
    assert stored.status_code == 200
    assert secret not in stored.text

    listed = client.get("/api/settings/keys")
    assert secret not in listed.text
    openai = next(item for item in listed.json()["keys"] if item["provider"] == "openai")
    assert openai["configured"] is True

    removed = client.delete("/api/settings/keys/openai")
    assert removed.status_code == 200
    openai = next(item for item in removed.json()["keys"] if item["provider"] == "openai")
    assert openai["configured"] is False


def test_job_evidence_endpoints(workbench: Workbench) -> None:
    client = workbench.client
    job_id = workbench.job_id

    job = client.get(f"/api/jobs/{job_id}")
    assert job.status_code == 200
    payload = job.json()
    assert payload["artifacts"]["video"] is True
    assert payload["artifacts"]["report"] is True
    assert payload["artifacts"]["script"] is True

    metadata = client.get(f"/api/jobs/{job_id}/metadata")
    transcript = client.get(f"/api/jobs/{job_id}/transcript")
    frames = client.get(f"/api/jobs/{job_id}/frames")
    entities = client.get(f"/api/jobs/{job_id}/entities")

    assert metadata.status_code == 200
    assert metadata.json()["duration"] > 40
    assert transcript.status_code == 200
    assert transcript.json()["segments"]
    assert frames.status_code == 200
    manifest = frames.json()
    assert manifest["frames"]
    assert entities.status_code == 200
    assert entities.json()["entities"]

    frame_path = manifest["frames"][0]["path"]
    relative = frame_path.removeprefix("frames/")
    frame = client.get(f"/api/jobs/{job_id}/frames/{relative}")
    assert frame.status_code == 200
    assert frame.headers["content-type"] == "image/jpeg"
    assert frame.content.startswith(b"\xff\xd8")

    ranged = client.get(f"/api/jobs/{job_id}/video", headers={"Range": "bytes=0-99"})
    assert ranged.status_code == 206
    assert len(ranged.content) == 100
    assert ranged.headers["content-range"].startswith("bytes 0-99/")

    head = client.head(f"/api/jobs/{job_id}/video")
    assert head.status_code == 200
    assert head.headers["accept-ranges"] == "bytes"

    invalid = client.get(f"/api/jobs/{job_id}/video", headers={"Range": "bytes=99999999-"})
    assert invalid.status_code == 416


def test_script_and_report_are_grounded(workbench: Workbench) -> None:
    script = workbench.script
    report = workbench.report
    valid_ids = {moment["moment_id"] for moment in script["moments"]}

    assert script["moments"]
    assert valid_ids
    assert all(moment["t_end"] > moment["t_start"] for moment in script["moments"])
    assert report["title"]
    assert report["tldr"]
    assert report["chapters"]
    for claim in report["claims"]:
        assert set(claim["moment_ids"]) <= valid_ids
    for chapter in report["chapters"]:
        for quote in chapter["quotes"]:
            assert quote["moment_id"] in valid_ids


def test_search_ask_and_chat(workbench: Workbench) -> None:
    client = workbench.client
    job_id = workbench.job_id
    valid_ids = {moment["moment_id"] for moment in workbench.script["moments"]}

    search = client.get("/api/search", params={"q": "Northwind", "job_id": job_id})
    assert search.status_code == 200
    assert search.json()["results"]

    asked = client.post(
        f"/api/jobs/{job_id}/ask",
        json={"question": "What grew by 42 percent?"},
    )
    assert asked.status_code == 200, asked.text
    answer = asked.json()
    assert answer["citations"]
    assert {citation["moment_id"] for citation in answer["citations"]} <= valid_ids
    assert "[0" in answer["answer"]

    with client.stream(
        "POST",
        f"/api/jobs/{job_id}/chat",
        json={"question": "What are the risks?"},
    ) as response:
        assert response.status_code == 200
        events = _read_sse(response)
    types = [event for event, _ in events]
    assert "status" in types
    assert "token" in types
    assert "done" in types
    done = next(payload for event, payload in events if event == "done")
    for citation in done["answer"]["citations"]:
        assert citation["moment_id"] in valid_ids


def test_workspace_memory_history(workbench: Workbench) -> None:
    client = workbench.client
    job_id = workbench.job_id

    created = client.post("/api/workspaces", json={"name": "Quarterly briefing"})
    assert created.status_code == 201, created.text
    workspace_id = created.json()["workspace_id"]

    asked = client.post(
        f"/api/jobs/{job_id}/ask",
        json={"question": "What grew by 42 percent?", "workspace_id": workspace_id},
    )
    assert asked.status_code == 200, asked.text
    assert asked.json()["workspace_id"] == workspace_id

    history = client.get(
        f"/api/jobs/{job_id}/history",
        params={"workspace_id": workspace_id},
    )
    assert history.status_code == 200
    roles = [turn["role"] for turn in history.json()["turns"]]
    assert roles == ["user", "assistant"]
    listed = client.get("/api/workspaces")
    assert workspace_id in {entry["workspace_id"] for entry in listed.json()["workspaces"]}


def test_job_events_sse_reaches_end(workbench: Workbench) -> None:
    client = workbench.client

    with client.stream("GET", f"/api/jobs/{workbench.job_id}/events") as response:
        assert response.status_code == 200
        events = _read_sse(response)

    names = [name for name, _ in events]
    assert names[0] == "snapshot"
    assert "progress" in names
    assert names[-1] == "end"


def test_upload_offset_conflict_and_incomplete_completion(workbench: Workbench) -> None:
    client = workbench.client

    created = client.post("/api/uploads", json={"filename": "clip.mp4", "size": 8})
    assert created.status_code == 201
    upload_id = created.json()["upload_id"]
    appended = client.patch(
        f"/api/uploads/{upload_id}",
        content=b"1234",
        headers={"X-Upload-Offset": "0"},
    )
    assert appended.status_code == 200

    conflict = client.patch(
        f"/api/uploads/{upload_id}",
        content=b"5678",
        headers={"X-Upload-Offset": "0"},
    )
    assert conflict.status_code == 409

    incomplete = client.post(f"/api/uploads/{upload_id}/complete")
    assert incomplete.status_code == 400


def test_url_submission_is_blocked_offline(workbench: Workbench) -> None:
    response = workbench.client.post(
        "/api/jobs/url",
        json={"url": "https://example.com/video.mp4"},
    )

    assert response.status_code == 400
    assert "offline" in response.text.lower()


def test_unknown_jobs_and_frames_return_errors(workbench: Workbench) -> None:
    client = workbench.client

    missing = client.get("/api/jobs/not-a-job")
    assert missing.status_code == 400

    traversal = client.get(f"/api/jobs/{workbench.job_id}/frames/%2E%2E%2Fmetadata.json")
    assert traversal.status_code == 404
    inaccessible = client.get(f"/api/jobs/{workbench.job_id}/frames/missing.jpg")
    assert inaccessible.status_code == 404


def test_startup_prunes_abandoned_upload_sessions(tmp_path: Path) -> None:
    settings = AppSettings(
        config_file=tmp_path / "config" / "config.json",
        data_dir=tmp_path / "data",
        profile=Profile.LITE,
        offline=True,
    )
    settings.ensure_directories()
    sessions = settings.data_dir / "uploads" / "sessions"
    stale = UploadSession.create(sessions, "old.mp4")
    fresh = UploadSession.create(sessions, "new.mp4")
    old = time.time() - 48 * 3600
    os.utime(stale.staging_dir, (old, old))
    for path in stale.staging_dir.iterdir():
        os.utime(path, (old, old))

    with TestClient(create_app(settings)):
        pass

    assert not stale.staging_dir.exists()
    assert fresh.staging_dir.exists()
