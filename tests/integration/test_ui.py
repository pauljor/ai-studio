"""The web interface over real HTTP on a random local port."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from collections.abc import Iterator
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from ai_video_studio.ui.server import make_server

MOCK = {"video": "mock", "script": "mock", "voice": "mock", "music": "mock", "sfx": "mock",
        "editing": "mock"}  # fmt: skip


@pytest.fixture
def server(root: Path) -> Iterator[ThreadingHTTPServer]:
    running = make_server(root, 0)
    thread = threading.Thread(target=running.serve_forever, daemon=True)
    thread.start()
    yield running
    running.shutdown()
    running.server_close()


def call(
    server: ThreadingHTTPServer,
    path: str,
    method: str = "GET",
    body: Any = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, bytes, Any]:
    data = body if isinstance(body, bytes) or body is None else json.dumps(body).encode()
    request = urllib.request.Request(
        f"http://127.0.0.1:{server.server_port}{path}",
        data=data,
        method=method,
        headers={"X-Studio": "1", **(headers or {})},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, response.read(), response.headers
    except urllib.error.HTTPError as error:
        return error.code, error.read(), error.headers


def get_json(server: ThreadingHTTPServer, path: str) -> Any:
    status, body, _ = call(server, path)
    assert status == 200, body
    return json.loads(body)


def wait(server: ThreadingHTTPServer, project: str) -> Any:
    for _ in range(600):
        state = get_json(server, f"/api/projects/{project}")
        if not state["running"]:
            return state
        threading.Event().wait(0.05)
    raise AssertionError("the run did not finish")


def test_create_run_edit_and_preset(server: ThreadingHTTPServer, root: Path) -> None:
    assert call(server, "/")[0] == 200
    assert "example-social" in get_json(server, "/api/options")["presets"]

    status, body, _ = call(
        server, "/api/projects", "POST",
        {"topic": "From the browser", "settings": {"providers": MOCK, "target_duration": 12}},
    )  # fmt: skip
    assert status == 200, body
    project = json.loads(body)["id"]
    assert call(server, f"/api/projects/{project}/run", "POST", {})[0] == 200
    state = wait(server, project)
    assert state["error"] == ""
    assert {s["status"] for s in state["stages"]} == {"done"}
    assert any(o["name"].endswith(".srt") for o in state["outputs"])

    picture = state["media"]["scene_001"]["visual"]
    status, whole, _ = call(server, picture)
    status_part, part, headers = call(server, picture, headers={"Range": "bytes=1-3"})
    assert (status, status_part, part) == (200, 206, whole[1:4])
    assert headers["Content-Range"].startswith("bytes 1-3/")

    script = state["script"]
    script["scenes"][0]["narration"] = "Rewritten in the browser."
    assert call(server, f"/api/projects/{project}/script", "PUT", script)[0] == 200
    assert call(
        server, f"/api/projects/{project}/regenerate", "POST",
        {"scene": "scene_001", "kind": "voice"},
    )[0] == 200  # fmt: skip
    state = wait(server, project)
    assert {s["name"]: s["status"] for s in state["stages"]}["assembly"] == "stale"

    changes = {"visual_style": "anime"}
    assert call(server, f"/api/projects/{project}/settings", "PUT", changes)[0] == 200
    body = {"name": "mine", "project": project}
    assert call(server, "/api/presets", "POST", body)[0] == 200
    assert (root / "library" / "presets" / "mine.json").is_file()


def test_asset_upload(server: ThreadingHTTPServer) -> None:
    status, body, _ = call(
        server, "/api/assets?kind=sfx&filename=Door%20Bell.wav&licence=CC0", "POST", b"RIFFxxxx"
    )
    assert status == 200, body
    assert get_json(server, "/api/assets")[0]["name"] == "door-bell"


def test_other_websites_cannot_drive_it(server: ThreadingHTTPServer) -> None:
    assert call(server, "/api/projects", headers={"Host": "evil.example"})[0] == 403
    request = urllib.request.Request(
        f"http://127.0.0.1:{server.server_port}/api/projects",
        data=b'{"topic": "x"}',
        method="POST",
    )
    with pytest.raises(urllib.error.HTTPError) as error:
        urllib.request.urlopen(request, timeout=10)
    assert error.value.code == 403
    assert get_json(server, "/api/projects") == []
    assert server.server_address[0] == "127.0.0.1"


@pytest.mark.parametrize(
    "path",
    [
        "/files/project/nothing/..%2F..%2Fconfig%2Fsettings.json",
        "/files/output/x/..%2F..%2F.env",
        "/../config/settings.json",
        "/api/projects/..%2F..",
    ],
)
def test_files_outside_the_project_are_not_served(server: ThreadingHTTPServer, path: str) -> None:
    assert call(server, path)[0] in (400, 404)


def test_errors_are_reported_as_json(server: ThreadingHTTPServer) -> None:
    status, body, _ = call(server, "/api/projects", "POST", {"topic": ""})
    assert status == 400 and "topic" in json.loads(body)["error"].lower()
    assert call(server, "/api/projects", "POST", b"[1]")[0] == 400
